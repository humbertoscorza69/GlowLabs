"""Complete lifecycle of a metered operation under a budget, driven by a
deterministic fake provider: repeated callbacks, refusal, lost responses,
retries after a worker death, job cancellation, recovery and expiry."""

from decimal import Decimal

import pytest
from sqlalchemy import text

from budget_helpers import ACTOR, TODAY, FakeProvider, call, ledger, make_budget, reservation, reserve, summary
from conftest import job_row, scalar, submit
from glowlabs.budgets import service
from glowlabs.budgets.metered import (
    Charged, NotCharged, OperationNotCharged, OperationUnresolved, run_metered,
)
from glowlabs.db.engine import tenant_tx
from glowlabs.jobs import queue
from glowlabs.worker.main import Worker
from queue_helpers import USAGE, cancel, claim_job, expire, fail, nothing_left_to_claim

D = Decimal


@pytest.fixture
def budget(ids, owner_engine):
    return make_budget(owner_engine, ids["org_a"], limit="10")


@pytest.fixture
def run(ids, worker_engine):
    """Run the metered operation as the worker role, like a job handler would."""
    def _run(provider, key, estimate="4", **kwargs):
        return run_metered(
            lambda: tenant_tx(worker_engine, org_id=ids["org_a"]), provider,
            org_id=ids["org_a"], category="research", provider=None, estimate=D(estimate),
            currency="USD", operation_key=key, actor=ACTOR, on=TODAY, **kwargs,
        )
    return _run


def _state(owner_engine, budget_id) -> tuple:
    s = summary(owner_engine, budget_id)
    return (s["actual_settled"], s["reserved_estimate"], s["unresolved_estimate"], s["available"])


def _only_reservation(owner_engine) -> dict:
    with owner_engine.connect() as conn:
        return dict(conn.execute(text("SELECT * FROM budget_reservations")).mappings().one())


def test_operation_reserves_dispatches_and_settles_once(run, budget, owner_engine):
    provider = FakeProvider()
    provider.next = Charged(D("2.75"), payload={"items": 3})
    outcome = run(provider, "operation-0001")
    assert outcome.payload == {"items": 3} and not outcome.replayed
    assert outcome.reservation["status"] == "settled"
    assert _state(owner_engine, budget) == (D("2.75"), D(0), D(0), D("7.25"))

    # The same operation requested again (retry, duplicate callback): no second
    # charge, no second ledger entry, the provider is not called again.
    for _ in range(3):
        assert run(provider, "operation-0001").replayed
    assert provider.executed == [_only_reservation(owner_engine)["provider_operation_id"]]
    assert _state(owner_engine, budget) == (D("2.75"), D(0), D(0), D("7.25"))
    assert ledger(owner_engine, outcome.reservation["id"]) == [
        ("reserved", "estimate", D(4), None),
        ("dispatched", None, None, None),
        ("settled", "actual", D("2.75"), None),
    ]


def test_budget_is_checked_before_anything_is_sent(run, budget, owner_engine):
    provider = FakeProvider()
    with pytest.raises(service.BudgetExceeded):
        run(provider, "operation-0001", estimate="10.5")
    assert provider.executed == [] and scalar(owner_engine, "SELECT count(*) FROM budget_reservations") == 0


def test_provider_refusal_releases_the_reservation(run, budget, owner_engine):
    provider = FakeProvider()
    provider.next = NotCharged("provider_rejected_request")
    with pytest.raises(OperationNotCharged):
        run(provider, "operation-0001")
    res = _only_reservation(owner_engine)
    assert (res["status"], res["resolution_reason"], res["actual_amount"]) == (
        "released", "provider_rejected_request", None)
    assert _state(owner_engine, budget) == (D(0), D(0), D(0), D(10))
    with pytest.raises(OperationNotCharged):  # asked again: still nothing charged, nothing resent
        run(provider, "operation-0001")
    assert provider.executed == [_only_reservation(owner_engine)["provider_operation_id"]]


def test_lost_response_requires_reconciliation_and_is_not_resent(run, budget, alice, ids, owner_engine):
    provider = FakeProvider()
    provider.next = ("charge_then_fail", "3")  # charged, then the reply was lost
    with pytest.raises(OperationUnresolved):
        run(provider, "operation-0001")
    res = _only_reservation(owner_engine)
    assert (res["status"], res["resolution_reason"]) == (
        "reconciliation_required", "outcome_unknown_after_dispatch")
    # Unknown is not zero: no actual amount, and the estimate still holds capacity.
    assert res["actual_amount"] is None
    assert _state(owner_engine, budget) == (D(0), D(0), D(4), D(6))
    with pytest.raises(OperationUnresolved):
        run(provider, "operation-0001")
    assert provider.executed == [_only_reservation(owner_engine)["provider_operation_id"]] and provider.lookups == []

    resolved = alice.post(
        f"/api/v1/orgs/{ids['org_a']}/budget-reservations/{res['id']}/resolve",
        json={"resolution": "settled", "actual_amount": "3", "note": "seen on the provider dashboard"},
    )
    assert resolved.status_code == 200
    assert _state(owner_engine, budget) == (D(3), D(0), D(0), D(7))


def test_retry_before_dispatch_reuses_the_reservation(run, budget, ids, worker_engine, owner_engine):
    # A worker reserved and died before sending anything.
    first, _ = reserve(worker_engine, ids["org_a"], "operation-0001", "4")
    provider = FakeProvider()
    outcome = run(provider, "operation-0001")
    assert outcome.reservation["id"] == first["id"] and not outcome.replayed
    assert provider.executed == [_only_reservation(owner_engine)["provider_operation_id"]] and provider.lookups == []
    assert scalar(owner_engine, "SELECT count(*) FROM budget_reservations") == 1
    assert _state(owner_engine, budget) == (D(1), D(0), D(0), D(9))


@pytest.mark.parametrize(
    ("provider_state", "expected_status", "expected_state"),
    [
        ("charged", "settled", (D("2.5"), D(0), D(0), D("7.5"))),
        ("no_record", "released", (D(0), D(0), D(0), D(10))),
        ("cannot_tell", "reconciliation_required", (D(0), D(0), D(4), D(6))),
    ],
)
def test_retry_after_dispatch_asks_the_provider_instead_of_resending(
    run, budget, ids, worker_engine, owner_engine, provider_state, expected_status, expected_state
):
    # A worker reserved, marked the dispatch and died: a charge may exist.
    first, _ = reserve(worker_engine, ids["org_a"], "operation-0001", "4")
    call(worker_engine, ids["org_a"], service.mark_dispatched, first["id"], ACTOR)
    provider = FakeProvider()
    if provider_state == "charged":
        provider.charges[first["provider_operation_id"]] = D("2.5")
    provider.can_look_up = provider_state != "cannot_tell"

    try:
        run(provider, "operation-0001")
    except (OperationNotCharged, OperationUnresolved):
        pass
    assert provider.executed == []  # never sent a second time
    assert provider.lookups == [first["provider_operation_id"]]
    assert reservation(owner_engine, first["id"])["status"] == expected_status
    assert _state(owner_engine, budget) == expected_state
    assert scalar(owner_engine, "SELECT count(*) FROM budget_reservations") == 1


def test_cancelling_a_queued_job_releases_its_undispatched_reservation(
    alice, ids, budget, app_engine, owner_engine
):
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    res, _ = reserve(app_engine, ids["org_a"], "operation-0001", "4", job_id=job_id)
    assert cancel(alice, ids, job_id) == "cancelled"
    closed = reservation(owner_engine, res["id"])
    assert (closed["status"], closed["resolution_reason"]) == ("released", "job_cancelled_before_dispatch")
    assert _state(owner_engine, budget) == (D(0), D(0), D(0), D(10))
    assert ledger(owner_engine, res["id"])[-1] == ("released", None, None, "job_cancelled_before_dispatch")
    assert scalar(owner_engine, "SELECT count(*) FROM audit_events WHERE entity_id = :i"
                                " AND action = 'budget.reservation_released'", i=res["id"]) == 1


def test_cancelling_a_running_job_after_dispatch_leaves_the_charge_unresolved(
    alice, ids, budget, worker_engine, owner_engine
):
    job_id, claim = claim_job(alice, ids, worker_engine)
    res, _ = reserve(worker_engine, ids["org_a"], "operation-0001", "4", job_id=job_id)
    call(worker_engine, ids["org_a"], service.mark_dispatched, res["id"], ACTOR)
    assert cancel(alice, ids, job_id) == "cancel_requested"
    assert reservation(owner_engine, res["id"])["status"] == "reserved"  # the job has not ended yet
    with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
        queue.finish_cancelled(conn, claim, USAGE, {})
    closed = reservation(owner_engine, res["id"])
    assert (closed["status"], closed["resolution_reason"], closed["actual_amount"]) == (
        "reconciliation_required", "job_cancelled_charge_unresolved", None)
    assert _state(owner_engine, budget) == (D(0), D(0), D(4), D(6))


def test_expired_lease_alone_does_not_release_a_reservation(alice, ids, budget, worker_engine, owner_engine):
    job_id, _ = claim_job(alice, ids, worker_engine)
    res, _ = reserve(worker_engine, ids["org_a"], "operation-0001", "4", job_id=job_id)
    call(worker_engine, ids["org_a"], service.mark_dispatched, res["id"], ACTOR)
    expire(owner_engine, job_id)                       # the worker died
    with worker_engine.begin() as conn:
        retry = queue.claim_next(conn, "second-worker", 30)   # recovery: attempt 2
    assert retry is not None and retry.attempt == 2
    assert reservation(owner_engine, res["id"])["status"] == "reserved"
    assert _state(owner_engine, budget) == (D(0), D(4), D(0), D(6))
    # The retried attempt reserves with the same key and gets the same reservation.
    again, created = reserve(worker_engine, ids["org_a"], "operation-0001", "4", job_id=job_id)
    assert (again["id"], created) == (res["id"], False)


def test_dead_lettered_job_closes_reservations_by_dispatch_state(alice, ids, budget, worker_engine, owner_engine):
    job_id, _ = claim_job(alice, ids, worker_engine)
    sent, _ = reserve(worker_engine, ids["org_a"], "operation-sent", "4", job_id=job_id)
    held, _ = reserve(worker_engine, ids["org_a"], "operation-held", "2", job_id=job_id)
    call(worker_engine, ids["org_a"], service.mark_dispatched, sent["id"], ACTOR)
    for attempt in (2, 3):  # every attempt is abandoned...
        expire(owner_engine, job_id)
        with worker_engine.begin() as conn:
            assert queue.claim_next(conn, "next-worker", 30).attempt == attempt
        assert reservation(owner_engine, sent["id"])["status"] == "reserved"
    expire(owner_engine, job_id)  # ...until the attempts are exhausted
    assert nothing_left_to_claim(worker_engine)
    assert job_row(owner_engine, job_id)["status"] == "dead_letter"
    assert reservation(owner_engine, sent["id"])["resolution_reason"] == "job_dead_letter_charge_unresolved"
    assert reservation(owner_engine, sent["id"])["status"] == "reconciliation_required"
    assert reservation(owner_engine, held["id"])["resolution_reason"] == "job_dead_letter_before_dispatch"
    assert reservation(owner_engine, held["id"])["status"] == "released"
    assert _state(owner_engine, budget) == (D(0), D(0), D(4), D(6))


def test_failed_and_retried_job_keeps_then_closes_its_reservation(alice, ids, budget, worker_engine, owner_engine):
    job_id, claim = claim_job(alice, ids, worker_engine)
    res, _ = reserve(worker_engine, ids["org_a"], "operation-0001", "4", job_id=job_id)
    assert fail(worker_engine, ids, claim, retryable=True) == "retry_wait"
    assert reservation(owner_engine, res["id"])["status"] == "reserved"   # the job will run again
    with worker_engine.begin() as conn:
        second = queue.claim_next(conn, "review-worker", 30)
    assert fail(worker_engine, ids, second, retryable=False) == "failed"
    assert reservation(owner_engine, res["id"])["status"] == "released"
    assert reservation(owner_engine, res["id"])["resolution_reason"] == "job_failed_before_dispatch"


def test_settled_reservation_is_untouched_when_its_job_ends(alice, ids, budget, run, worker_engine, owner_engine):
    job_id, claim = claim_job(alice, ids, worker_engine)
    outcome = run(FakeProvider(), "operation-0001", job_id=claim.job_id)
    assert fail(worker_engine, ids, claim, retryable=False) == "failed"
    after = reservation(owner_engine, outcome.reservation["id"])
    assert (after["status"], after["actual_amount"]) == ("settled", D(1))
    assert len(ledger(owner_engine, after["id"])) == 3
    assert str(after["job_id"]) == job_id


def test_expiry_sweep_closes_orphaned_reservations_only(alice, ids, budget, settings, worker_engine, owner_engine):
    idle, _ = reserve(worker_engine, ids["org_a"], "operation-idle", "1")
    sent, _ = reserve(worker_engine, ids["org_a"], "operation-sent", "2")
    fresh, _ = reserve(worker_engine, ids["org_a"], "operation-fresh", "1")
    job_id, _ = claim_job(alice, ids, worker_engine)
    busy, _ = reserve(worker_engine, ids["org_a"], "operation-busy", "1", job_id=job_id)
    call(worker_engine, ids["org_a"], service.mark_dispatched, sent["id"], ACTOR)
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE budget_reservations SET expires_at = now() - interval '1 minute'"
                          " WHERE id <> :fresh"), {"fresh": fresh["id"]})

    worker = Worker(settings, worker_engine)
    assert worker.sweep_budgets() == 2
    assert worker.sweep_budgets() == 0  # idempotent
    statuses = {key: reservation(owner_engine, r["id"]) for key, r in
                {"idle": idle, "sent": sent, "fresh": fresh, "busy": busy}.items()}
    assert (statuses["idle"]["status"], statuses["idle"]["resolution_reason"]) == (
        "released", "expired_before_dispatch")
    assert (statuses["sent"]["status"], statuses["sent"]["resolution_reason"]) == (
        "reconciliation_required", "expired_charge_unresolved")
    assert statuses["fresh"]["status"] == "reserved"   # not expired
    assert statuses["busy"]["status"] == "reserved"    # its job is still running
    assert _state(owner_engine, budget) == (D(0), D(2), D(2), D(6))
    # The sweep is the only budget function the worker may call across tenants.
    with pytest.raises(Exception, match="permission denied"), worker_engine.begin() as conn:
        conn.execute(text("SELECT budget_close_open_reservation(:i, 'x', 'x')"), {"i": fresh["id"]})


def test_unmetered_work_creates_no_reservation_and_no_charge(alice, ids, budget, settings, worker_engine, owner_engine):
    """The snapshot job runs on local computing: it is not a metered operation,
    so no budget is touched and its cost stays unknown with a reason."""
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    assert Worker(settings, worker_engine).run_once()
    assert job_row(owner_engine, job_id)["status"] == "succeeded"
    assert scalar(owner_engine, "SELECT count(*) FROM budget_reservations") == 0
    assert scalar(owner_engine, "SELECT cost_null_reason FROM usage_events WHERE job_id = :j",
                  j=job_id) == "local_compute_not_metered"
    assert scalar(owner_engine, "SELECT cost_amount FROM usage_events WHERE job_id = :j", j=job_id) is None
    assert _state(owner_engine, budget) == (D(0), D(0), D(0), D(10))
