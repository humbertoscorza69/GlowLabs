"""Review findings FND-R1 and FND-R2: the identity a provider sees belongs to
one reservation of one tenant, and an operation key is bound to its request."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from budget_helpers import ACTOR, TODAY, FakeProvider, call, make_budget, reservation, reserve
from conftest import scalar
from glowlabs.budgets import service
from glowlabs.budgets.fingerprint import UnsupportedRequest, canonical, request_fingerprint
from glowlabs.budgets.metered import Charged, OperationNotCharged, OperationUnresolved, run_metered
from glowlabs.db.engine import tenant_tx

D = Decimal
KEY = "research-0001"


def run(engine, org, provider, request=None, key=KEY, **kwargs):
    return run_metered(
        lambda: tenant_tx(engine, org_id=org), provider,
        org_id=org, category="research", provider=None, estimate=D("1"), currency="USD",
        operation_key=key, actor=ACTOR, on=TODAY, request=request, **kwargs,
    )


@pytest.fixture
def budgets(ids, owner_engine):
    return {org: make_budget(owner_engine, ids[org]) for org in ("org_a", "org_b")}


def _rows(owner_engine) -> list[dict]:
    with owner_engine.connect() as conn:
        return [dict(r) for r in conn.execute(
            text("SELECT * FROM budget_reservations ORDER BY created_at, id")).mappings()]


# --- FND-R1: provider operation identity -----------------------------------

def test_same_caller_key_in_two_tenants_never_shares_a_provider_result(budgets, ids, worker_engine, owner_engine):
    provider = FakeProvider()  # one provider account, idempotent per identity
    provider.next = Charged(D("1"))
    first = run(worker_engine, ids["org_a"], provider, {"private": "tenant-a"})
    second = run(worker_engine, ids["org_b"], provider, {"private": "tenant-b"})

    a, b = _rows(owner_engine)
    assert (a["organization_id"], b["organization_id"]) == (ids["org_a"], ids["org_b"])
    assert a["operation_key"] == b["operation_key"] == KEY
    assert a["provider_operation_id"] != b["provider_operation_id"]
    assert provider.executed == [a["provider_operation_id"], b["provider_operation_id"]]
    assert provider.requests == {
        a["provider_operation_id"]: {"private": "tenant-a"},
        b["provider_operation_id"]: {"private": "tenant-b"},
    }
    assert first.reservation["id"] == a["id"] and second.reservation["id"] == b["id"]
    # The caller's key itself never reaches the provider.
    assert KEY not in provider.executed and all(KEY not in sent for sent in provider.executed)


def test_identity_is_derived_from_the_reservation_and_assigned_by_the_database(budgets, ids, app_engine, owner_engine):
    res, _ = reserve(app_engine, ids["org_a"], KEY)
    assert res["provider_identity_scheme"] == "reservation_v1"
    assert res["provider_operation_id"] == f"glr1-{res['id']}"
    # A runtime role cannot choose an identity or create a legacy one.
    with tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
        forged = conn.execute(text(
            "INSERT INTO budget_reservations (organization_id, budget_id, operation_key, request_hash,"
            " request_fingerprint, provider_identity_scheme, provider_operation_id, amount_reserved,"
            " currency, expires_at, actor_label)"
            " VALUES (:o, :b, 'forged-key-0001', 'h', 'v1:' || repeat('0', 64), 'legacy_operation_key',"
            " :victim, 1, 'USD', now(), 'x') RETURNING id, provider_identity_scheme, provider_operation_id"),
            {"o": ids["org_a"], "b": budgets["org_a"], "victim": res["provider_operation_id"]}).one()
    assert (forged[1], forged[2]) == ("reservation_v1", f"glr1-{forged[0]}")
    # A new reservation without a request fingerprint is refused.
    with pytest.raises(IntegrityError), owner_engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO budget_reservations (organization_id, budget_id, operation_key, request_hash,"
            " amount_reserved, currency, expires_at, actor_label)"
            " VALUES (:o, :b, 'no-fingerprint-1', 'h', 1, 'USD', now(), 'x')"),
            {"o": ids["org_a"], "b": budgets["org_a"]})
    # The identity and the fingerprint can never be changed, by anyone.
    for column, value in (
        ("provider_operation_id", "glr1-00000000-0000-0000-0000-000000000000"),
        ("provider_identity_scheme", "legacy_operation_key"),
        ("request_fingerprint", "v1:" + "1" * 64),
        ("request_hash", "other"),
    ):
        with pytest.raises(IntegrityError), owner_engine.begin() as conn:
            conn.execute(text(f"UPDATE budget_reservations SET {column} = :v WHERE id = :i"),
                         {"v": value, "i": res["id"]})


def test_execution_retry_and_lookup_use_one_identity(budgets, ids, worker_engine, owner_engine):
    org = ids["org_a"]
    # Reserved by a worker that died before sending: the retry executes under
    # the identity of that same reservation.
    early, _ = reserve(worker_engine, org, "retry-before-0001", request={"q": 1})
    provider = FakeProvider()
    run(worker_engine, org, provider, {"q": 1}, key="retry-before-0001")
    assert provider.executed == [early["provider_operation_id"]] and provider.lookups == []

    # Charged, reply lost: the reservation needs reconciliation and repeats
    # send nothing.
    provider = FakeProvider()
    provider.next = ("charge_then_fail", "0.75")
    with pytest.raises(OperationUnresolved) as lost:
        run(worker_engine, org, provider, {"q": 2}, key="lost-reply-0001")
    identity = lost.value.reservation["provider_operation_id"]
    with pytest.raises(OperationUnresolved):
        run(worker_engine, org, provider, {"q": 2}, key="lost-reply-0001")
    assert provider.executed == [identity] and provider.lookups == []

    # Dispatched by a worker that died: the retry looks the operation up under
    # the identity the first attempt would have executed with, and settles.
    crashed, _ = reserve(worker_engine, org, "retry-after-0001", request={"q": 3})
    call(worker_engine, org, service.mark_dispatched, crashed["id"], ACTOR)
    provider = FakeProvider()
    provider.charges[crashed["provider_operation_id"]] = D("0.5")
    outcome = run(worker_engine, org, provider, {"q": 3}, key="retry-after-0001")
    assert provider.lookups == [crashed["provider_operation_id"]] and provider.executed == []
    assert outcome.replayed and outcome.reservation["actual_amount"] == D("0.5")
    assert reservation(owner_engine, crashed["id"])["provider_operation_id"] == crashed["provider_operation_id"]


def test_lookup_cannot_find_another_tenants_charge(budgets, ids, worker_engine, owner_engine):
    # Tenant A was charged under a key; tenant B crashed after dispatching the
    # same key. B's recovery must not settle with A's charge.
    provider = FakeProvider()
    provider.next = Charged(D("0.9"), {"private": "tenant-a"})
    run(worker_engine, ids["org_a"], provider, {"private": "tenant-a"})
    crashed, _ = reserve(worker_engine, ids["org_b"], KEY, request={"private": "tenant-b"})
    call(worker_engine, ids["org_b"], service.mark_dispatched, crashed["id"], ACTOR)
    with pytest.raises(OperationNotCharged):  # the provider has no record under B's identity
        run(worker_engine, ids["org_b"], provider, {"private": "tenant-b"})
    assert provider.lookups == [crashed["provider_operation_id"]]
    assert reservation(owner_engine, crashed["id"])["actual_amount"] is None


# --- FND-R2: the key is bound to the request --------------------------------

def test_identical_request_is_idempotent_and_executes_once(budgets, ids, worker_engine, owner_engine):
    provider = FakeProvider()
    request = {"query": "coffee", "limit": 20, "since": date(2026, 1, 1), "price": D("1.50")}
    first = run(worker_engine, ids["org_a"], provider, request, operation_type="search", operation_version=2)
    same = {"price": D("1.5"), "since": date(2026, 1, 1), "limit": 20, "query": "coffee"}  # other order, 1.5 == 1.50
    for _ in range(3):
        again = run(worker_engine, ids["org_a"], provider, same, operation_type="search", operation_version=2)
        assert again.replayed and again.reservation["id"] == first.reservation["id"]
    assert len(provider.executed) == 1 and scalar(owner_engine, "SELECT count(*) FROM budget_reservations") == 1
    assert scalar(owner_engine, "SELECT count(*) FROM budget_ledger") == 3


@pytest.mark.parametrize("state", ["reserved", "dispatched", "settled", "unresolved"])
@pytest.mark.parametrize("change", [
    {"request": {"query": "different"}},
    {"request": {"query": "original", "extra": None}},
    {"request": {"query": ["original"]}},
    {"operation_type": "other-operation"},
    {"operation_version": 2},
])
def test_changed_request_conflicts_before_anything_is_sent_or_replayed(
    budgets, ids, worker_engine, owner_engine, state, change
):
    org = ids["org_a"]
    original = {"request": {"query": "original"}, "operation_type": "search", "operation_version": 1}
    provider = FakeProvider()
    if state in ("reserved", "dispatched"):
        res, _ = reserve(worker_engine, org, KEY, **original)
        if state == "dispatched":
            call(worker_engine, org, service.mark_dispatched, res["id"], ACTOR)
    else:
        if state == "unresolved":
            provider.next = TimeoutError("no reply")
        try:
            run(worker_engine, org, provider, **original)
        except OperationUnresolved:
            pass
    before = (_rows(owner_engine), list(provider.executed), scalar(owner_engine, "SELECT count(*) FROM budget_ledger"))

    with pytest.raises(service.OperationKeyConflict):
        run(worker_engine, org, provider, **{**original, **change})

    assert provider.lookups == [] and provider.executed == before[1]
    assert _rows(owner_engine) == before[0]
    assert scalar(owner_engine, "SELECT count(*) FROM budget_ledger") == before[2]


def test_values_of_different_types_are_different_requests(budgets, ids, app_engine):
    reserve(app_engine, ids["org_a"], KEY, request={"n": 1})
    for other in ({"n": "1"}, {"n": D("1")}, {"n": True}, {"n": None}, {}):
        with pytest.raises(service.OperationKeyConflict):
            reserve(app_engine, ids["org_a"], KEY, request=other)
    assert reserve(app_engine, ids["org_a"], KEY, request={"n": 1})[1] is False


@pytest.mark.parametrize("bad", [
    1.5, {"x": 0.1}, {1, 2}, object(), datetime(2026, 1, 1), {"$int": "1"}, {1: "x"},
    D("NaN"), "\ud800", [[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[["deep"]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]],
])
def test_unsupported_request_is_refused_before_reserving(budgets, ids, worker_engine, owner_engine, bad):
    provider = FakeProvider()
    with pytest.raises(UnsupportedRequest):
        run(worker_engine, ids["org_a"], provider, bad)
    assert provider.executed == [] and scalar(owner_engine, "SELECT count(*) FROM budget_reservations") == 0


def test_only_the_fingerprint_is_stored(budgets, ids, worker_engine, owner_engine):
    secret = "sentinel-private-brief-7f3a"
    run(worker_engine, ids["org_a"], FakeProvider(), {"prompt": secret, "token": secret.encode()})
    with owner_engine.connect() as conn:
        for table in ("budget_reservations", "budget_ledger", "audit_events"):
            rows = conn.execute(text(f"SELECT t::text FROM {table} t")).scalars().all()
            assert rows and not any(secret in row for row in rows), table
    row = _rows(owner_engine)[0]
    assert row["request_fingerprint"].startswith("v1:") and len(row["request_fingerprint"]) == 67


def test_fingerprint_is_deterministic_and_scoped():
    base = dict(
        org_id=UUID("11111111-1111-1111-1111-111111111111"), operation_key="research-0001",
        operation_type="search", operation_version=1, category="research", provider="apify",
        amount=D("1.000000"), currency="USD", job_id=None,
        request={"b": [1, "1", D("1.0"), None, True], "a": {"when": datetime(2026, 1, 1, 12, tzinfo=timezone.utc)}},
    )
    fixed = request_fingerprint(**base)
    # Pinned: a change of the canonical form must be a new fingerprint version.
    assert fixed == "v1:0b04ab8dd9ad8bd5da9430c1afe970bcf0722e6bf9abed9c1ae471a21a7a9114"
    plus_two = timezone(timedelta(hours=2))
    equal = {**base, "amount": D("1"), "request": {
        "a": {"when": datetime(2026, 1, 1, 14, tzinfo=plus_two)}, "b": (1, "1", D("1.00"), None, True)}}
    assert request_fingerprint(**equal) == fixed
    for field, value in (
        ("org_id", UUID("22222222-2222-2222-2222-222222222222")), ("operation_key", "research-0002"),
        ("operation_type", "scrape"), ("operation_version", 2), ("category", "other"), ("provider", None),
        ("amount", D("1.000001")), ("currency", "EUR"), ("job_id", UUID("33333333-3333-3333-3333-333333333333")),
        ("request", None),
    ):
        assert request_fingerprint(**{**base, field: value}) != fixed, field
    assert canonical({"k": b"abc"}) == canonical({"k": bytearray(b"abc")}) != canonical({"k": b"abd"})
    assert canonical(date(2026, 1, 1)) != canonical("2026-01-01")
    for bad_operation in ({"operation_type": ""}, {"operation_version": 0}, {"operation_version": True}):
        with pytest.raises(UnsupportedRequest):
            request_fingerprint(**{**base, **bad_operation})
