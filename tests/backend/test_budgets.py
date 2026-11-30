"""Budgets and reservations: capacity, idempotency, concurrency, immutability,
permissions and tenant isolation. Semantics: docs/budgets.md."""

import threading
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from budget_helpers import ACTOR, TODAY, call, ledger, make_budget, reservation, reserve, summary
from conftest import scalar
from glowlabs.budgets import service
from glowlabs.db.engine import tenant_tx

D = Decimal


def _amounts(owner_engine, budget_id) -> tuple:
    s = summary(owner_engine, budget_id)
    return (s["actual_settled"], s["reserved_estimate"], s["unresolved_estimate"], s["available"])


def test_reserving_holds_capacity_and_refuses_to_exceed_the_limit(ids, app_engine, owner_engine):
    budget = make_budget(owner_engine, ids["org_a"], limit="10")
    first, created = reserve(app_engine, ids["org_a"], "operation-0001", "6")
    assert created and first["status"] == "reserved" and first["actual_amount"] is None
    assert _amounts(owner_engine, budget) == (D(0), D(6), D(0), D(4))

    with pytest.raises(service.BudgetExceeded) as refused:
        reserve(app_engine, ids["org_a"], "operation-0002", "4.000001")
    assert refused.value.available == D(4)
    reserve(app_engine, ids["org_a"], "operation-0003", "4")  # exactly the rest fits
    assert _amounts(owner_engine, budget) == (D(0), D(10), D(0), D(0))
    assert scalar(owner_engine, "SELECT count(*) FROM budget_reservations") == 2


def test_no_applicable_budget_means_no_reservation(ids, app_engine, owner_engine):
    with pytest.raises(service.NoBudget):
        reserve(app_engine, ids["org_a"], "operation-0001")
    make_budget(owner_engine, ids["org_a"], category="ai_inference")              # other category
    make_budget(owner_engine, ids["org_a"], month=TODAY.replace(year=TODAY.year - 1))  # other month
    make_budget(owner_engine, ids["org_b"])                                       # other tenant
    with pytest.raises(service.NoBudget):
        reserve(app_engine, ids["org_a"], "operation-0001")
    closed = make_budget(owner_engine, ids["org_a"], status="closed")
    with pytest.raises(service.NoBudget):
        reserve(app_engine, ids["org_a"], "operation-0001")
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE budgets SET status = 'active' WHERE id = :i"), {"i": closed})
    with pytest.raises(service.CurrencyMismatch):
        reserve(app_engine, ids["org_a"], "operation-0001", currency="EUR")
    assert scalar(owner_engine, "SELECT count(*) FROM budget_reservations") == 0


def test_provider_budget_is_preferred_over_the_category_budget(ids, app_engine, owner_engine):
    general = make_budget(owner_engine, ids["org_a"], limit="100")
    specific = make_budget(owner_engine, ids["org_a"], limit="2", provider="apify")
    assert reserve(app_engine, ids["org_a"], "operation-0001", provider="apify")[0]["budget_id"] == specific
    assert reserve(app_engine, ids["org_a"], "operation-0002", provider="other-tool")[0]["budget_id"] == general
    with pytest.raises(service.BudgetExceeded):  # the specific limit applies, not the larger one
        reserve(app_engine, ids["org_a"], "operation-0003", "2", provider="apify")


def test_same_operation_key_reserves_once(ids, app_engine, owner_engine):
    budget = make_budget(owner_engine, ids["org_a"], limit="10")
    first, created = reserve(app_engine, ids["org_a"], "operation-0001", "3")
    again, created_again = reserve(app_engine, ids["org_a"], "operation-0001", "3")
    assert (created, created_again) == (True, False) and again["id"] == first["id"]
    assert _amounts(owner_engine, budget)[1] == D(3)
    assert ledger(owner_engine, first["id"]) == [("reserved", "estimate", D(3), None)]
    with pytest.raises(service.OperationKeyConflict):
        reserve(app_engine, ids["org_a"], "operation-0001", "4")


def test_concurrent_reservations_cannot_overspend(ids, app_engine, owner_engine):
    budget = make_budget(owner_engine, ids["org_a"], limit="10")
    barrier = threading.Barrier(24)
    results: list[str] = []

    def attempt(n: int) -> None:
        barrier.wait()
        try:
            reserve(app_engine, ids["org_a"], f"operation-{n:04d}", "1")
            results.append("reserved")
        except service.BudgetExceeded:
            results.append("refused")

    threads = [threading.Thread(target=attempt, args=(n,)) for n in range(24)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert (results.count("reserved"), results.count("refused")) == (10, 14)
    assert _amounts(owner_engine, budget) == (D(0), D(10), D(0), D(0))


def test_concurrent_requests_with_one_key_create_one_reservation(ids, app_engine, owner_engine):
    budget = make_budget(owner_engine, ids["org_a"], limit="10")
    barrier = threading.Barrier(8)
    seen: list[tuple] = []

    def attempt() -> None:
        barrier.wait()
        res, created = reserve(app_engine, ids["org_a"], "operation-same", "2")
        seen.append((res["id"], created))

    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len({rid for rid, _ in seen}) == 1 and sum(created for _, created in seen) == 1
    assert _amounts(owner_engine, budget)[1] == D(2)


def test_settling_records_the_actual_charge_once(ids, app_engine, owner_engine):
    budget = make_budget(owner_engine, ids["org_a"], limit="10")
    res, _ = reserve(app_engine, ids["org_a"], "operation-0001", "5")
    call(app_engine, ids["org_a"], service.mark_dispatched, res["id"], ACTOR)
    settled = call(app_engine, ids["org_a"], service.settle, res["id"], D("3.25"), ACTOR)
    assert settled["status"] == "settled" and settled["actual_amount"] == D("3.25")
    # The estimate no longer counts: 5 estimated + 3.25 actual is never 8.25.
    assert _amounts(owner_engine, budget) == (D("3.25"), D(0), D(0), D("6.75"))

    audits = scalar(owner_engine, "SELECT count(*) FROM audit_events WHERE entity_id = :i", i=res["id"])
    for _ in range(3):  # repeated completion callbacks
        assert call(app_engine, ids["org_a"], service.settle, res["id"], D("3.25"), ACTOR)["status"] == "settled"
    assert _amounts(owner_engine, budget) == (D("3.25"), D(0), D(0), D("6.75"))
    assert [e[0] for e in ledger(owner_engine, res["id"])] == ["reserved", "dispatched", "settled"]
    assert scalar(owner_engine, "SELECT count(*) FROM audit_events WHERE entity_id = :i", i=res["id"]) == audits

    with pytest.raises(service.SettlementConflict):
        call(app_engine, ids["org_a"], service.settle, res["id"], D("9"), ACTOR)
    with pytest.raises(service.InvalidTransition):
        call(app_engine, ids["org_a"], service.release, res["id"], "late", ACTOR, confirmed_no_charge=True)
    assert reservation(owner_engine, res["id"])["actual_amount"] == D("3.25")


def test_releasing_frees_capacity_once_and_never_after_dispatch_unconfirmed(ids, app_engine, owner_engine):
    budget = make_budget(owner_engine, ids["org_a"], limit="10")
    res, _ = reserve(app_engine, ids["org_a"], "operation-0001", "5")
    for _ in range(3):
        released = call(app_engine, ids["org_a"], service.release, res["id"], "operation_skipped", ACTOR)
    assert released["status"] == "released" and released["actual_amount"] is None
    assert _amounts(owner_engine, budget) == (D(0), D(0), D(0), D(10))
    assert ledger(owner_engine, res["id"])[1:] == [("released", None, None, "operation_skipped")]
    with pytest.raises(service.InvalidTransition):
        call(app_engine, ids["org_a"], service.settle, res["id"], D(1), ACTOR)

    sent, _ = reserve(app_engine, ids["org_a"], "operation-0002", "5")
    call(app_engine, ids["org_a"], service.mark_dispatched, sent["id"], ACTOR)
    with pytest.raises(service.ChargeMayBeUnresolved):
        call(app_engine, ids["org_a"], service.release, sent["id"], "timeout", ACTOR)
    assert reservation(owner_engine, sent["id"])["status"] == "reserved"
    assert _amounts(owner_engine, budget)[1] == D(5)


def test_unknown_outcome_keeps_capacity_held_and_is_never_zero(ids, app_engine, owner_engine):
    budget = make_budget(owner_engine, ids["org_a"], limit="10")
    res, _ = reserve(app_engine, ids["org_a"], "operation-0001", "6")
    call(app_engine, ids["org_a"], service.mark_dispatched, res["id"], ACTOR)
    for _ in range(2):
        uncertain = call(app_engine, ids["org_a"], service.mark_uncertain, res["id"], "timeout", ACTOR)
    assert uncertain["status"] == "reconciliation_required"
    assert uncertain["actual_amount"] is None and uncertain["closed_at"] is None
    assert _amounts(owner_engine, budget) == (D(0), D(0), D(6), D(4))
    with pytest.raises(service.BudgetExceeded):
        reserve(app_engine, ids["org_a"], "operation-0002", "5")
    with pytest.raises(service.ChargeMayBeUnresolved):
        call(app_engine, ids["org_a"], service.release, res["id"], "guess", ACTOR)
    assert [e[0] for e in ledger(owner_engine, res["id"])] == ["reserved", "dispatched", "reconciliation_required"]


def test_actual_charge_above_the_limit_is_recorded_and_blocks_new_reservations(
    alice, ids, app_engine, owner_engine
):
    budget = make_budget(owner_engine, ids["org_a"], limit="10")
    res, _ = reserve(app_engine, ids["org_a"], "operation-0001", "8")
    call(app_engine, ids["org_a"], service.settle, res["id"], D("12.5"), ACTOR)
    assert _amounts(owner_engine, budget) == (D("12.5"), D(0), D(0), D("-2.5"))
    with pytest.raises(service.BudgetExceeded):
        reserve(app_engine, ids["org_a"], "operation-0002", "0.01")
    shown = alice.get(f"/api/v1/orgs/{ids['org_a']}/budgets").json()["items"][0]
    assert shown["over_limit"] is True and shown["available"] == "-2.500000"


def test_final_reservations_and_the_ledger_cannot_be_rewritten(ids, app_engine, owner_engine):
    make_budget(owner_engine, ids["org_a"], limit="10")
    res, _ = reserve(app_engine, ids["org_a"], "operation-0001", "5")
    with pytest.raises(IntegrityError), owner_engine.begin() as conn:  # even the schema owner
        conn.execute(text("UPDATE budget_reservations SET amount_reserved = 1 WHERE id = :i"), {"i": res["id"]})
    call(app_engine, ids["org_a"], service.settle, res["id"], D(2), ACTOR)
    for statement in (
        "UPDATE budget_reservations SET actual_amount = 0 WHERE id = :i",
        "UPDATE budget_reservations SET status = 'reserved', actual_amount = NULL, closed_at = NULL WHERE id = :i",
    ):
        with pytest.raises(IntegrityError), owner_engine.begin() as conn:
            conn.execute(text(statement), {"i": res["id"]})
    for statement in (
        "UPDATE budget_ledger SET amount = 0",
        "DELETE FROM budget_ledger",
        "DELETE FROM budget_reservations",
        "DELETE FROM budgets",
    ):
        with pytest.raises(DBAPIError, match="permission denied"), tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
            conn.execute(text(statement))
    with pytest.raises(IntegrityError), owner_engine.begin() as conn:  # unknown is never a zero
        conn.execute(text(
            "INSERT INTO budget_reservations (organization_id, budget_id, operation_key, request_hash,"
            " request_fingerprint, amount_reserved, currency, status, expires_at, actor_label)"
            " SELECT organization_id, id, 'operation-forged', 'h', 'v1:' || repeat('0', 64), 1, 'USD', 'settled', now(), 'x'"
            " FROM budgets"))


def test_budgets_and_ledger_are_isolated_per_tenant(alice, bob, ids, app_engine, owner_engine):
    budget_a = make_budget(owner_engine, ids["org_a"], limit="10")
    budget_b = make_budget(owner_engine, ids["org_b"], limit="10")
    res_a, _ = reserve(app_engine, ids["org_a"], "operation-shared-key", "4")
    res_b, _ = reserve(app_engine, ids["org_b"], "operation-shared-key", "7")  # keys are per tenant
    assert res_a["id"] != res_b["id"]
    call(app_engine, ids["org_a"], service.mark_uncertain, res_a["id"], "timeout", ACTOR)

    with tenant_tx(app_engine, org_id=ids["org_b"]) as conn:
        for table in ("budgets", "budget_reservations", "budget_ledger"):
            orgs = conn.execute(text(f"SELECT DISTINCT organization_id FROM {table}")).scalars().all()
            assert orgs == [ids["org_b"]], table
        with pytest.raises(service.ReservationNotFound):
            service.settle(conn, res_a["id"], D(1), ACTOR)
    with app_engine.connect() as conn:  # no tenant context
        assert conn.execute(text("SELECT count(*) FROM budget_reservations")).scalar() == 0
    with pytest.raises(IntegrityError), owner_engine.begin() as conn:  # cross-tenant reference
        conn.execute(text(
            "INSERT INTO budget_reservations (organization_id, budget_id, operation_key, request_hash,"
            " request_fingerprint, amount_reserved, currency, expires_at, actor_label)"
            " VALUES (:o, :b, 'operation-cross', 'h', 'v1:' || repeat('0', 64), 1, 'USD', now(), 'x')"),
            {"o": ids["org_a"], "b": budget_b})

    a, b = ids["org_a"], ids["org_b"]
    resolve = {"resolution": "released", "note": "checked with the provider"}
    for response in (
        bob.get(f"/api/v1/orgs/{a}/budgets"),
        bob.get(f"/api/v1/orgs/{b}/budgets/{budget_a}/reservations"),
        bob.get(f"/api/v1/orgs/{b}/budgets/{budget_a}/ledger"),
        bob.patch(f"/api/v1/orgs/{b}/budgets/{budget_a}", json={"version": 1, "limit_amount": "999"}),
        bob.post(f"/api/v1/orgs/{b}/budget-reservations/{res_a['id']}/resolve", json=resolve),
        bob.post(f"/api/v1/orgs/{a}/budget-reservations/{res_a['id']}/resolve", json=resolve),
    ):
        assert response.status_code == 404, response.text
    listed = bob.get(f"/api/v1/orgs/{b}/budgets").json()["items"]
    assert [item["id"] for item in listed] == [str(budget_b)]
    assert listed[0]["reserved_estimate"] == "7.000000"
    assert reservation(owner_engine, res_a["id"])["status"] == "reconciliation_required"
    assert summary(owner_engine, budget_a)["unresolved_estimate"] == D(4)
    assert alice.get(f"/api/v1/orgs/{a}/budgets").json()["items"][0]["unresolved_count"] == 1


def test_budget_api_management_roles_and_reconciliation(alice, client_for, ids, app_engine, owner_engine):
    org = ids["org_a"]
    body = {"category": "research", "provider": "apify", "period_month": TODAY.isoformat(),
            "currency": "USD", "limit_amount": "20"}
    for email in ("editor@aurora.test", "viewer@aurora.test"):
        member = client_for(email)
        assert member.get(f"/api/v1/orgs/{org}/budgets").status_code == 403
        assert member.post(f"/api/v1/orgs/{org}/budgets", json=body).status_code == 403

    created = alice.post(f"/api/v1/orgs/{org}/budgets", json=body)
    assert created.status_code == 201, created.text
    budget = created.json()
    assert budget["period_month"] == TODAY.replace(day=1).isoformat()
    assert (budget["available"], budget["actual_settled"], budget["over_limit"]) == ("20.000000", "0.000000", False)
    duplicate = alice.post(f"/api/v1/orgs/{org}/budgets", json=body)
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "budget_exists"
    for bad in ({"limit_amount": "-1"}, {"currency": "usd"}, {"category": "bribes"}, {"provider": "../x"},
                {"organization_id": str(ids["org_b"])}):
        assert alice.post(f"/api/v1/orgs/{org}/budgets", json={**body, **bad}).status_code == 422

    path = f"/api/v1/orgs/{org}/budgets/{budget['id']}"
    assert alice.patch(path, json={"version": 1, "limit_amount": "5"}).json()["version"] == 2
    stale = alice.patch(path, json={"version": 1, "limit_amount": "50"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "version_conflict"

    res, _ = reserve(app_engine, org, "operation-0001", "4", provider="apify")
    resolve = f"/api/v1/orgs/{org}/budget-reservations/{res['id']}/resolve"
    settle = {"resolution": "settled", "actual_amount": "3.5", "note": "amount from the provider invoice"}
    not_yet = alice.post(resolve, json=settle)
    assert not_yet.status_code == 409
    assert not_yet.json()["error"]["code"] == "reservation_not_awaiting_reconciliation"
    call(app_engine, org, service.mark_dispatched, res["id"], ACTOR)
    call(app_engine, org, service.mark_uncertain, res["id"], "timeout", ACTOR)
    assert alice.post(resolve, json={"resolution": "settled", "note": "no amount"}).status_code == 422
    assert alice.post(resolve, json={**settle, "resolution": "released"}).status_code == 422
    assert client_for("editor@aurora.test").post(resolve, json=settle).status_code == 403
    resolved = alice.post(resolve, json=settle)
    assert resolved.status_code == 200, resolved.text
    assert (resolved.json()["status"], resolved.json()["actual_amount"]) == ("settled", "3.500000")
    assert resolved.json()["resolution_note"] == settle["note"]
    assert alice.post(resolve, json=settle).status_code == 409  # already resolved

    shown = alice.get(path + "/reservations").json()["items"]
    assert [(r["status"], r["amount_reserved"], r["actual_amount"]) for r in shown] == [
        ("settled", "4.000000", "3.500000")]
    entries = alice.get(path + "/ledger").json()["items"]
    assert {(e["entry_type"], e["amount_kind"]) for e in entries} == {
        ("reserved", "estimate"), ("dispatched", None), ("reconciliation_required", None), ("settled", "actual")}
    after = alice.get(f"/api/v1/orgs/{org}/budgets").json()["items"][0]
    assert (after["actual_settled"], after["available"]) == ("3.500000", "1.500000")
