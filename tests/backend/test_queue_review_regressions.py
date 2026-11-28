"""Regression tests for the VS-01 review findings R1 and R2
(docs/reviews/2026-11-27-vs01.md). R3 is in test_abandoned_attempt_usage.py.

R1  a persisted cancellation wins over any handler failure
R2  an expired lease owns nothing, replaced or not

The first test of each section is the reviewer's probe, promoted from
docs/reviews/queue_regression_probes.py.
"""

import threading
import time

import pytest
from sqlalchemy import text

from conftest import handler_command, job_row, scalar, submit, wait_for
from glowlabs.db.engine import tenant_tx
from glowlabs.jobs import queue
from glowlabs.jobs.queue import StaleLeaseError, Usage
from glowlabs.worker.main import Worker
from queue_helpers import (
    RESULT, USAGE, WRITES, audit_rows, cancel, claim_job, expire, fail,
    nothing_left_to_claim, usage_rows,
)


# --- R1: cancellation wins over handler failure ---------------------------------


def test_cancellation_wins_over_retryable_failure(alice, ids, worker_engine, owner_engine):
    job_id, claim = claim_job(alice, ids, worker_engine)
    assert cancel(alice, ids, job_id) == "cancel_requested"
    assert fail(worker_engine, ids, claim) == "cancelled"
    assert job_row(owner_engine, job_id)["status"] == "cancelled"


@pytest.mark.parametrize(
    ("retryable", "code", "max_attempts"),
    [
        (True, "attempt_timeout", 3),    # would have been retry_wait
        (True, "handler_crashed", 1),    # would have been dead_letter
        (False, "invalid_result", 3),    # would have been failed
        (True, "worker_shutdown", 3),    # shutdown while cancelling
    ],
)
def test_cancellation_wins_over_every_kind_of_failure(
    alice, ids, worker_engine, owner_engine, retryable, code, max_attempts
):
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE jobs SET max_attempts = :m WHERE id = :j"),
                     {"m": max_attempts, "j": job_id})
    with worker_engine.begin() as conn:
        claim = queue.claim_next(conn, "w", 30)
    cancel(alice, ids, job_id)

    assert fail(worker_engine, ids, claim, retryable=retryable, code=code) == "cancelled"

    job = job_row(owner_engine, job_id)
    assert job["status"] == "cancelled" and job["finished_at"] is not None
    assert (job["lease_owner"], job["lease_expires_at"]) == (None, None)
    assert nothing_left_to_claim(worker_engine)  # it never runs again
    assert job_row(owner_engine, job_id)["attempt"] == 1

    # One usage record for the attempt, with what the worker measured.
    (usage,) = usage_rows(owner_engine, job_id)
    assert (usage["attempt"], usage["outcome"], usage["usage_source"]) == (
        1, "cancelled", "worker_measured")
    assert usage["duration_ms"] == 7
    # The audit trail says why it ended, and keeps the error that lost.
    events = audit_rows(owner_engine, job_id)
    assert [e["action"] for e in events] == [
        "job.submitted", "job.claimed", "job.cancel_requested", "job.cancelled"]
    assert events[-1]["data"]["reason"] == "cancel_requested_before_failure"
    assert events[-1]["data"]["error_code"] == code
    assert events[-1]["data"]["usage_event_id"] == str(usage["id"])


@pytest.mark.parametrize(
    ("retryable", "max_attempts", "expected"),
    [(True, 3, "retry_wait"), (True, 1, "dead_letter"), (False, 3, "failed")],
)
def test_failure_without_cancellation_is_unchanged(
    alice, ids, worker_engine, owner_engine, retryable, max_attempts, expected
):
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE jobs SET max_attempts = :m WHERE id = :j"),
                     {"m": max_attempts, "j": job_id})
    with worker_engine.begin() as conn:
        claim = queue.claim_next(conn, "w", 30)
    assert fail(worker_engine, ids, claim, retryable=retryable) == expected
    assert job_row(owner_engine, job_id)["status"] == expected
    (usage,) = usage_rows(owner_engine, job_id)
    assert usage["outcome"] == "failed"


def test_cancellation_committing_while_the_failure_waits_still_wins(
    alice, ids, app_engine, worker_engine, owner_engine
):
    """The cancellation holds the row; the failure arrives and has to wait."""
    job_id, claim = claim_job(alice, ids, worker_engine)
    user_id = alice.me["user"]["id"]
    outcome: dict = {}

    with tenant_tx(app_engine, user_id=user_id, org_id=ids["org_a"]) as cancel_tx:
        _, result = queue.request_cancel(
            cancel_tx, job_id=job_id, user_id=user_id, actor_label="test")
        assert result == "cancel_requested"  # not committed yet
        thread = threading.Thread(
            target=lambda: outcome.update(status=fail(worker_engine, ids, claim)), daemon=True)
        thread.start()
        time.sleep(0.5)
        assert thread.is_alive()  # blocked on the row lock, has decided nothing
    thread.join(timeout=10)

    assert outcome == {"status": "cancelled"}
    assert job_row(owner_engine, job_id)["status"] == "cancelled"
    assert nothing_left_to_claim(worker_engine)


def test_cancellation_arriving_while_the_failure_commits_still_wins(
    alice, ids, worker_engine, owner_engine
):
    """The other order: the failure holds the row; the cancellation waits."""
    job_id, claim = claim_job(alice, ids, worker_engine)
    response: dict = {}

    with tenant_tx(worker_engine, org_id=ids["org_a"]) as fail_tx:
        status = queue.fail_attempt(
            fail_tx, claim, error={"code": "x"}, retryable=True,
            retry_delay_seconds=0, usage=USAGE)
        assert status == "retry_wait"  # not committed yet
        thread = threading.Thread(
            target=lambda: response.update(status=cancel(alice, ids, job_id)), daemon=True)
        thread.start()
        time.sleep(0.5)
        assert thread.is_alive()
    thread.join(timeout=10)

    # The retry was scheduled first, so the cancellation closes it directly.
    assert response == {"status": "cancelled"}
    assert job_row(owner_engine, job_id)["status"] == "cancelled"
    assert nothing_left_to_claim(worker_engine)
    assert job_row(owner_engine, job_id)["attempt"] == 1


def test_worker_handler_crash_after_cancellation_ends_cancelled(
    alice, ids, settings, worker_engine, owner_engine, tmp_path
):
    """End to end: the worker has not noticed the cancellation (no heartbeat
    yet) when its handler crashes with a retryable error."""
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    started = tmp_path / "started"
    worker = Worker(
        settings, worker_engine, worker_id="w-crash", lease_seconds=30, heartbeat_interval=60,
        handler_command=handler_command("late_crash_handler.py", started, 1.5),
    )
    thread = threading.Thread(target=worker.run_once, daemon=True)
    thread.start()
    wait_for(started.exists)
    assert cancel(alice, ids, job_id) == "cancel_requested"
    thread.join(timeout=20)
    assert not thread.is_alive()

    assert job_row(owner_engine, job_id)["status"] == "cancelled"
    events = audit_rows(owner_engine, job_id)
    assert events[-1]["data"]["error_code"] == "handler_crashed"
    assert worker.run_once() is False
    assert len(usage_rows(owner_engine, job_id)) == 1


def test_worker_shutdown_after_cancellation_ends_cancelled(
    alice, ids, settings, worker_engine, owner_engine, tmp_path
):
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    pid_file = tmp_path / "pids.json"
    worker = Worker(
        settings, worker_engine, worker_id="w-stop", lease_seconds=30, heartbeat_interval=60,
        handler_command=handler_command("slow_handler.py", pid_file, 120, 0),
    )
    thread = threading.Thread(target=worker.run_once, daemon=True)
    thread.start()
    wait_for(pid_file.exists)
    assert cancel(alice, ids, job_id) == "cancel_requested"
    worker.shutdown.set()
    thread.join(timeout=20)
    assert not thread.is_alive()

    assert job_row(owner_engine, job_id)["status"] == "cancelled"
    events = audit_rows(owner_engine, job_id)
    assert events[-1]["data"]["error_code"] == "worker_shutdown"
    # A new worker after the restart finds nothing to run.
    assert Worker(settings, worker_engine, worker_id="w-next").run_once() is False
    assert job_row(owner_engine, job_id)["attempt"] == 1


# --- R2: an expired lease owns nothing ------------------------------------------


def test_expired_lease_cannot_be_renewed(alice, ids, worker_engine, owner_engine):
    job_id, claim = claim_job(alice, ids, worker_engine)
    expire(owner_engine, job_id)
    with pytest.raises(StaleLeaseError):
        with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
            queue.heartbeat(conn, claim, 30)


@pytest.mark.parametrize("write", sorted(WRITES))
def test_no_write_after_expiration_before_any_replacement(
    alice, ids, worker_engine, owner_engine, write
):
    job_id, claim = claim_job(alice, ids, worker_engine)
    expire(owner_engine, job_id)
    before = job_row(owner_engine, job_id)

    with pytest.raises(StaleLeaseError):
        with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
            WRITES[write](conn, claim)

    # Nobody replaced the worker, and still nothing was written.
    assert job_row(owner_engine, job_id) == before
    assert before["lease_owner"] == "review-worker" and before["status"] == "running"
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0
    assert usage_rows(owner_engine, job_id) == []
    assert [e["action"] for e in audit_rows(owner_engine, job_id)] == [
        "job.submitted", "job.claimed"]


@pytest.mark.parametrize("write", sorted(WRITES))
def test_no_write_after_expiration_and_replacement(
    alice, ids, worker_engine, owner_engine, write
):
    job_id, stale = claim_job(alice, ids, worker_engine)
    expire(owner_engine, job_id)
    with worker_engine.begin() as conn:
        current = queue.claim_next(conn, "replacement", 30)
    assert (current.attempt, current.fencing_token) == (2, stale.fencing_token + 1)
    before = job_row(owner_engine, job_id)

    with pytest.raises(StaleLeaseError):
        with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
            WRITES[write](conn, stale)

    assert job_row(owner_engine, job_id) == before
    assert before["lease_owner"] == "replacement"
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0
    # Only the recovery record of the abandoned attempt exists.
    assert [(u["attempt"], u["usage_source"]) for u in usage_rows(owner_engine, job_id)] == [
        (1, "queue_recovery")]


@pytest.mark.parametrize("write", ["finish_cancelled", "fail_retryable", "fail_final"])
def test_cancellation_paths_cannot_bypass_the_expiration_guard(
    alice, ids, worker_engine, owner_engine, write
):
    """An expired worker cannot close a job as cancelled either: the queue's
    recovery does that, and records the attempt as abandoned."""
    job_id, claim = claim_job(alice, ids, worker_engine)
    cancel(alice, ids, job_id)
    expire(owner_engine, job_id)

    with pytest.raises(StaleLeaseError):
        with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
            WRITES[write](conn, claim)
    assert job_row(owner_engine, job_id)["status"] == "cancel_requested"
    assert usage_rows(owner_engine, job_id) == []

    assert nothing_left_to_claim(worker_engine)  # recovery closes it
    assert job_row(owner_engine, job_id)["status"] == "cancelled"
    assert [u["usage_source"] for u in usage_rows(owner_engine, job_id)] == ["queue_recovery"]


def test_active_owner_can_renew_report_and_complete(alice, ids, worker_engine, owner_engine):
    job_id, claim = claim_job(alice, ids, worker_engine, lease=5)
    first_expiry = job_row(owner_engine, job_id)["lease_expires_at"]
    org = ids["org_a"]

    with tenant_tx(worker_engine, org_id=org) as conn:
        assert queue.heartbeat(conn, claim, 60) == "running"
    assert job_row(owner_engine, job_id)["lease_expires_at"] > first_expiry
    with tenant_tx(worker_engine, org_id=org) as conn:
        queue.report_progress(conn, claim, 40, "stage")
    with tenant_tx(worker_engine, org_id=org) as conn:
        queue.complete(conn, claim, RESULT, Usage(outcome="succeeded", duration_ms=1,
                                                  resources_null_reason="test"))
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["progress"]) == ("succeeded", 100)
    assert [u["usage_source"] for u in usage_rows(owner_engine, job_id)] == ["worker_measured"]


def test_heartbeat_renewal_is_measured_from_database_time(alice, ids, worker_engine, owner_engine):
    job_id, claim = claim_job(alice, ids, worker_engine)
    with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
        queue.heartbeat(conn, claim, 100)
    remaining = scalar(
        owner_engine,
        "SELECT extract(epoch FROM lease_expires_at - clock_timestamp()) FROM jobs WHERE id = :j",
        j=job_id,
    )
    assert 95 < remaining <= 100


@pytest.mark.parametrize("write", ["heartbeat", "complete"])
def test_lease_expiring_while_the_write_waits_for_a_lock_is_rejected(
    alice, ids, worker_engine, owner_engine, write
):
    """The lease is valid when the write starts and expires while the write is
    blocked on the row. The decision must use the time after the lock was
    obtained, not the time the statement or its transaction started."""
    job_id, claim = claim_job(alice, ids, worker_engine)
    errors: list[BaseException] = []

    def attempt_write() -> None:
        try:
            with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
                WRITES[write](conn, claim)
        except BaseException as exc:  # noqa: BLE001 - reported to the test thread
            errors.append(exc)

    with owner_engine.begin() as blocker:
        blocker.execute(
            text("UPDATE jobs SET lease_expires_at = clock_timestamp() + interval '1 second'"
                 " WHERE id = :j"),
            {"j": job_id},
        )
    with owner_engine.begin() as blocker:
        # Holds the row without changing it, like any concurrent reader-for-update.
        blocker.execute(text("SELECT 1 FROM jobs WHERE id = :j FOR UPDATE"), {"j": job_id})
        thread = threading.Thread(target=attempt_write, daemon=True)
        thread.start()
        time.sleep(1.6)  # the lease expires while the write is waiting
        assert thread.is_alive()
    thread.join(timeout=10)

    assert len(errors) == 1 and isinstance(errors[0], StaleLeaseError)
    job = job_row(owner_engine, job_id)
    assert job["status"] == "running" and job["lease_expires_at"] is not None
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0
    assert usage_rows(owner_engine, job_id) == []


def test_worker_whose_lease_expired_unnoticed_discards_its_result(
    alice, ids, settings, worker_engine, owner_engine, tmp_path
):
    """End to end, no replacement worker: the handler finishes after the lease
    ran out (no heartbeat renewed it). The result must not be committed."""
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    worker = Worker(
        settings, worker_engine, worker_id="w-slow", lease_seconds=1, heartbeat_interval=60,
        handler_command=handler_command("slow_handler.py", tmp_path / "pids.json", 2, 0),
    )
    assert worker.run_once() is True  # StaleLeaseError is handled inside

    job = job_row(owner_engine, job_id)
    assert (job["status"], job["lease_owner"], job["attempt"]) == ("running", "w-slow", 1)
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0
    assert usage_rows(owner_engine, job_id) == []
