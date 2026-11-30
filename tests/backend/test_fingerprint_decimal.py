"""Review finding FND-R2a: Decimal values in a request are fingerprinted
exactly and independently of the decimal context, and fingerprints stored by
the earlier version are never reinterpreted."""

import decimal
from decimal import Decimal, localcontext
from uuid import UUID

import pytest
from sqlalchemy import text

from budget_helpers import ACTOR, TODAY, FakeProvider, call, make_budget, reserve
from conftest import scalar
from glowlabs.budgets import fingerprint, service
from glowlabs.budgets.fingerprint import UnsupportedRequest, canonical, request_fingerprint
from glowlabs.budgets.metered import OperationUnresolved, run_metered
from glowlabs.db.engine import tenant_tx

D = Decimal
KEY = "decimal-0001"
HIGH_A = D("1.12345678901234567890123456781")
HIGH_B = D("1.12345678901234567890123456782")
BASE = dict(
    org_id=UUID("11111111-1111-1111-1111-111111111111"), operation_key="research-0001",
    operation_type="search", operation_version=1, category="research", provider="apify",
    amount=D("1.500000"), currency="USD", job_id=None,
)
PLAIN = {"b": [1, "1", None, True], "a": {"q": "coffee"}}

# Decimal contexts that would round, clamp or raise if any arithmetic happened.
ALL_TRAPS = [decimal.Inexact, decimal.Rounded, decimal.Subnormal, decimal.Clamped,
             decimal.Overflow, decimal.Underflow, decimal.InvalidOperation, decimal.FloatOperation]
CONTEXTS = {
    "precision 1": dict(prec=1),
    "precision 6": dict(prec=6),
    "round up": dict(prec=3, rounding=decimal.ROUND_UP),
    "round down": dict(prec=3, rounding=decimal.ROUND_DOWN),
    "round floor": dict(prec=5, rounding=decimal.ROUND_FLOOR),
    "tight exponents": dict(prec=4, Emin=-2, Emax=2, clamp=1),
    "every trap": dict(prec=2, Emin=-1, Emax=1, traps=ALL_TRAPS),
    "huge precision": dict(prec=5000),
}
VALUES = [
    HIGH_A, HIGH_B, D("1.234567"), D("-1234567890.0987654321000"), D("0.000000000000000000000000000001"),
    D("123456789012345678901234567890123456789012345678901234567890"), D("1E+400"), D("-9.99E-400"),
    D("0"), D("-0.000"), D("5E-7"), D("1.50"),
]


def _under(settings: dict, function, *args):
    with localcontext() as context:
        for name, value in settings.items():
            if name == "traps":
                for signal in value:
                    context.traps[signal] = True
            else:
                setattr(context, name, value)
        return function(*args)


# --- the canonical form ------------------------------------------------------

def test_distinct_high_precision_decimals_stay_distinct():
    assert canonical(HIGH_A) != canonical(HIGH_B)
    digits = "1" * 400
    near = [D(digits + "1"), D(digits + "2"), D(f"0.{digits}1"), D(f"0.{digits}2"), D(f"{digits}.{digits}3")]
    assert len({canonical(v)["$decimal"] for v in near}) == len(near)
    assert canonical(D("1E+400")) != canonical(D("1E+401")) != canonical(D("1E-400"))
    assert canonical(D("1.5")) != canonical(D("-1.5"))


def test_numerically_equal_decimals_are_equal():
    for group in (
        ["1.5", "1.50", "1.5000000000000000000000000000000000000000", "15E-1", "0.15E+1", "150E-2"],
        ["100", "1E+2", "100.000", "0.1E+3"],
        ["-0.001", "-1E-3", "-0.00100"],
        ["1E+400", "10E+399", "1.000E+400"],
    ):
        forms = {canonical(D(text_))["$decimal"] for text_ in group}
        assert len(forms) == 1, group
    assert canonical(D((0, (0, 0, 1, 5, 0), -2))) == canonical(D("1.5"))  # leading zero digits


def test_every_zero_is_one_value():
    zeros = ["0", "-0", "0.000", "-0.000", "0E+50", "-0E-50", "0E+999999999"]
    assert {canonical(D(z))["$decimal"] for z in zeros} == {"0"}
    assert canonical(D("0")) != canonical(D("1E-999999999")) != canonical(0)


@pytest.mark.parametrize("name", CONTEXTS)
def test_canonical_form_does_not_depend_on_the_decimal_context(name):
    request = {"values": VALUES, "nested": [{"price": HIGH_A}]}
    expected = canonical(request)
    expected_print = request_fingerprint(**BASE, request=request)
    assert _under(CONTEXTS[name], canonical, request) == expected
    assert _under(CONTEXTS[name], lambda: request_fingerprint(**BASE, request=request)) == expected_print
    # The amount of the reservation is rounded the same way everywhere too.
    for raw in ("2.0000005", "2.0000015", "1.2345678", "7", "0.0000004"):
        assert _under(CONTEXTS[name], service.money, D(raw)) == service.money(D(raw)), raw
    assert service.money(D("2.0000005")) == D("2.000000") and service.money(D("2.0000015")) == D("2.000002")


def test_extreme_exponents_stay_exact_and_compact():
    cases = {
        "1E+999999999999999": "1e999999999999999", "-1.2E-999999999999999": "-12e-1000000000000000",
        "1.000E+1000000": "1e1000000", "123000E-1000003": "123e-1000000",
    }
    for raw, expected in cases.items():
        with localcontext() as context:  # the default exponent limits would refuse these
            context.Emax, context.Emin = decimal.MAX_EMAX, decimal.MIN_EMIN
            value = D(raw)
        for settings in ({}, CONTEXTS["every trap"], CONTEXTS["tight exponents"]):
            assert _under(settings, canonical, value) == {"$decimal": expected}
    for bad in (D("NaN"), D("sNaN"), D("Infinity"), D("-Infinity")):
        with pytest.raises(UnsupportedRequest):
            canonical(bad)


def test_fingerprint_versions_are_pinned():
    request = {"b": [1, "1", None, True, __import__("datetime").date(2026, 1, 1)], "a": {"q": "coffee"}}
    # Recorded from the code of commit 64f1cff: v1 for a request without Decimal
    # values must keep producing exactly this, or stored v1 rows stop matching.
    assert request_fingerprint(**BASE, request=request, _version="v1") == (
        "v1:376003ea9bce7213d1992605b4ad930345b7306bad00f4e6977fd17c6fba3e19")
    current = request_fingerprint(**BASE, request=request)
    assert current.startswith("v2:") and current[3:] != "376003ea9bce7213d1992605b4ad930345b7306bad00f4e6977fd17c6fba3e19"
    stored_v1 = "v1:" + "0" * 64
    assert fingerprint.fingerprint_as_stored(stored_v1, **BASE, request=request).startswith("v1:")
    assert fingerprint.fingerprint_as_stored(current, **BASE, request=request) == current
    # v1 cannot verify a request that holds a Decimal anywhere; unknown versions verify nothing.
    for holding in (D("1"), [D("1")], {"a": {"b": (1, D("0"))}}):
        assert fingerprint.fingerprint_as_stored(stored_v1, **BASE, request=holding) is None
    assert fingerprint.fingerprint_as_stored("v3:" + "0" * 64, **BASE, request=request) is None


# --- end to end --------------------------------------------------------------

def run(engine, org, provider, request, key=KEY):
    return run_metered(
        lambda: tenant_tx(engine, org_id=org), provider, org_id=org, category="research",
        provider=None, estimate=D("1"), currency="USD", operation_key=key, actor=ACTOR,
        on=TODAY, request=request,
    )


def _rows(owner_engine) -> list[dict]:
    with owner_engine.connect() as conn:
        return [dict(r) for r in conn.execute(
            text("SELECT * FROM budget_reservations ORDER BY created_at, id")).mappings()]


@pytest.fixture
def budget(ids, owner_engine):
    return make_budget(owner_engine, ids["org_a"])


def test_changed_decimal_request_is_a_conflict_and_nothing_is_replayed(budget, ids, worker_engine, owner_engine):
    provider = FakeProvider()
    first = run(worker_engine, ids["org_a"], provider, {"value": HIGH_A, "limit": D("10.00")})
    before = (_rows(owner_engine), scalar(owner_engine, "SELECT count(*) FROM budget_ledger"))
    for changed in (
        {"value": HIGH_B, "limit": D("10.00")},
        {"value": HIGH_A, "limit": D("10.000000000000000000000000000001")},
        {"value": HIGH_A.quantize(D("1." + "0" * 27)), "limit": D("10.00")},  # what v1 rounded it to
        {"value": -HIGH_A, "limit": D("10.00")},
    ):
        with pytest.raises(service.OperationKeyConflict):
            run(worker_engine, ids["org_a"], provider, changed)
    assert provider.executed == [first.reservation["provider_operation_id"]] and provider.lookups == []
    assert (_rows(owner_engine), scalar(owner_engine, "SELECT count(*) FROM budget_ledger")) == before


def test_identical_decimal_request_replays_under_any_context(budget, ids, worker_engine, owner_engine):
    provider = FakeProvider()
    first = run(worker_engine, ids["org_a"], provider, {"value": HIGH_A, "limit": D("10.00"), "zero": D("0")})
    assert first.reservation["request_fingerprint"].startswith("v2:")
    same = {"zero": D("-0.0"), "limit": D("1E+1"), "value": D(str(HIGH_A) + "000")}
    for name in ("precision 1", "precision 6", "round up", "tight exponents"):
        again = _under(CONTEXTS[name], run, worker_engine, ids["org_a"], provider, same)
        assert again.replayed and again.reservation["id"] == first.reservation["id"], name
    assert len(provider.executed) == 1 and scalar(owner_engine, "SELECT count(*) FROM budget_reservations") == 1


# --- fingerprints stored by version 1 ---------------------------------------

@pytest.fixture
def reserve_as_v1(monkeypatch, ids, worker_engine):
    """Write a reservation the way the code of migration 0007 did (prefix v1)."""
    def _reserve(key, request, state):
        with monkeypatch.context() as patched:
            patched.setattr(service, "request_fingerprint",
                            lambda **fields: request_fingerprint(**fields, _version="v1"))
            res, created = reserve(worker_engine, ids["org_a"], key, request=request)
        assert created and res["request_fingerprint"].startswith("v1:")
        if state != "reserved":
            call(worker_engine, ids["org_a"], service.mark_dispatched, res["id"], ACTOR)
        if state == "settled":
            call(worker_engine, ids["org_a"], service.settle, res["id"], D("0.5"), ACTOR)
        if state == "unresolved":
            call(worker_engine, ids["org_a"], service.mark_uncertain, res["id"], "timeout", ACTOR)
        return res
    return _reserve


@pytest.mark.parametrize("state", ["reserved", "dispatched", "settled", "unresolved"])
def test_v1_reservation_without_decimals_is_still_verified_exactly(
    budget, ids, worker_engine, owner_engine, reserve_as_v1, state
):
    res = reserve_as_v1(KEY, PLAIN, state)
    provider = FakeProvider()
    provider.charges[res["provider_operation_id"]] = D("0.5")
    # A changed request is the ordinary conflict, decided with the v1 form.
    with pytest.raises(service.OperationKeyConflict) as conflict:
        run(worker_engine, ids["org_a"], provider, {**PLAIN, "a": {"q": "tea"}})
    assert type(conflict.value) is service.OperationKeyConflict
    assert provider.executed == [] and provider.lookups == []

    # The identical request continues under the same provider identity.
    try:
        outcome = run(worker_engine, ids["org_a"], provider, PLAIN)
    except OperationUnresolved:
        assert state == "unresolved" and provider.executed == [] and provider.lookups == []
    else:
        assert outcome.reservation["id"] == res["id"]
        assert provider.executed == ([res["provider_operation_id"]] if state == "reserved" else [])
        assert provider.lookups == ([res["provider_operation_id"]] if state == "dispatched" else [])
    row = _rows(owner_engine)[0]
    assert row["request_fingerprint"] == res["request_fingerprint"]  # never rewritten as v2
    assert row["provider_operation_id"] == res["provider_operation_id"]
    assert scalar(owner_engine, "SELECT count(*) FROM budget_reservations") == 1


@pytest.mark.parametrize("state", ["reserved", "dispatched", "settled", "unresolved"])
def test_v1_reservation_cannot_verify_a_decimal_request_and_fails_closed(
    budget, ids, worker_engine, owner_engine, reserve_as_v1, state
):
    request = {"value": HIGH_A}
    res = reserve_as_v1(KEY, request, state)
    before = (_rows(owner_engine), scalar(owner_engine, "SELECT count(*) FROM budget_ledger"))
    provider = FakeProvider()
    for attempt in (request, {"value": HIGH_B}, {"value": D("1")}):
        with pytest.raises(service.UnverifiableFingerprint):  # even the identical request
            run(worker_engine, ids["org_a"], provider, attempt)
    with pytest.raises(service.OperationKeyConflict) as conflict:  # verifiable, and different
        run(worker_engine, ids["org_a"], provider, PLAIN)
    assert type(conflict.value) is service.OperationKeyConflict
    # Nothing was executed, looked up, replayed or written.
    assert provider.executed == [] and provider.lookups == []
    assert (_rows(owner_engine), scalar(owner_engine, "SELECT count(*) FROM budget_ledger")) == before

    # It is closed by the normal rules, with its provider identity intact.
    with owner_engine.begin() as conn:
        if state in ("reserved", "dispatched"):
            conn.execute(text("UPDATE budget_reservations SET expires_at = now() - interval '1 minute'"))
        closed = conn.execute(text("SELECT budget_expire_stale_reservations()")).scalar()
    row = _rows(owner_engine)[0]
    expected = {"reserved": "released", "dispatched": "reconciliation_required",
                "settled": "settled", "unresolved": "reconciliation_required"}[state]
    assert (row["status"], closed) == (expected, 1 if state in ("reserved", "dispatched") else 0)
    assert row["provider_operation_id"] == res["provider_operation_id"] == f"glr1-{res['id']}"
    # A new key for the same work is accepted and written as v2.
    fresh = run(worker_engine, ids["org_a"], FakeProvider(), request, key="decimal-0002")
    assert fresh.reservation["request_fingerprint"].startswith("v2:")
