"""Regression tests for VS-01 review finding R3
(docs/reviews/2026-11-27-vs01.md): an abandoned attempt gets exactly one usage
record with explicit unknowns, reason and provenance.

The first test is the reviewer's probe, promoted from
docs/reviews/queue_regression_probes.py. The upgrade of a database already at
revision 0002 is covered in test_migrations.py.
"""

import threading

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from conftest import job_row, scalar, submit
from glowlabs.db.engine import tenant_tx
from glowlabs.jobs import queue
from glowlabs.jobs.queue import Usage
from queue_helpers import (
    RESULT, UNKNOWN, audit_rows, cancel, claim_job, expire, fail,
    nothing_left_to_claim, usage_rows,
)


# --- R3: unknown usage for abandoned attempts -----------------------------------


def assert_unknown_usage(row: dict, attempt: int) -> None:
    assert (row["attempt"], row["kind"], row["outcome"]) == (attempt, "job_attempt", "abandoned")
    assert row["usage_source"] == "queue_recovery"  # provenance: not a worker measurement
    for column in ("duration_ms", "cpu_user_ms", "cpu_system_ms", "peak_memory_bytes",
                   "input_tokens", "output_tokens", "cost_amount", "cost_currency", "cost_kind",
                   "provider", "model"):
        assert row[column] is None, column  # nothing invented, not even a zero
    assert row["resources_null_reason"] == UNKNOWN
    assert row["tokens_null_reason"] == UNKNOWN
    assert row["cost_null_reason"] == UNKNOWN


def test_expired_attempt_has_unknown_usage_record(alice, ids, worker_engine, owner_engine):
    job_id, _claim = claim_job(alice, ids, worker_engine)
    expire(owner_engine, job_id)
    with worker_engine.begin() as conn:
        recovered = queue.claim_next(conn, "replacement", 30)
    assert recovered.attempt == 2
    assert scalar(owner_engine,
                  "SELECT count(*) FROM usage_events WHERE job_id = :j AND attempt = 1",
                  j=job_id) == 1


def test_retried_attempt_usage_is_explicitly_unknown_and_linked(
    alice, ids, worker_engine, owner_engine
):
    job_id, _claim = claim_job(alice, ids, worker_engine)
    expire(owner_engine, job_id)
    with worker_engine.begin() as conn:
        recovered = queue.claim_next(conn, "replacement", 30)

    (abandoned,) = usage_rows(owner_engine, job_id)
    assert_unknown_usage(abandoned, 1)
    expired = [e for e in audit_rows(owner_engine, job_id) if e["action"] == "job.lease_expired"]
    assert len(expired) == 1
    assert expired[0]["data"]["usage_event_id"] == str(abandoned["id"])
    assert expired[0]["data"]["previous_owner"] == "review-worker"

    # The replacement attempt is measured normally and gets its own record.
    with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
        queue.complete(conn, recovered, RESULT, Usage(outcome="succeeded", duration_ms=3,
                                                      resources_null_reason="test"))
    assert [(u["attempt"], u["outcome"], u["usage_source"])
            for u in usage_rows(owner_engine, job_id)] == [
        (1, "abandoned", "queue_recovery"), (2, "succeeded", "worker_measured")]


def test_expired_attempt_with_cancellation_pending_has_unknown_usage(
    alice, ids, worker_engine, owner_engine
):
    job_id, _claim = claim_job(alice, ids, worker_engine)
    cancel(alice, ids, job_id)
    expire(owner_engine, job_id)
    assert nothing_left_to_claim(worker_engine)

    assert job_row(owner_engine, job_id)["status"] == "cancelled"
    (abandoned,) = usage_rows(owner_engine, job_id)
    assert_unknown_usage(abandoned, 1)
    last = audit_rows(owner_engine, job_id)[-1]
    assert last["action"] == "job.cancelled"
    assert last["data"]["reason"] == "lease_expired_while_cancelling"
    assert last["data"]["usage_event_id"] == str(abandoned["id"])
    # Later polls do not add anything.
    assert nothing_left_to_claim(worker_engine)
    assert len(usage_rows(owner_engine, job_id)) == 1


def test_attempts_exhausted_into_dead_letter_each_have_one_usage_record(
    alice, ids, worker_engine, owner_engine
):
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    for attempt in (1, 2, 3):
        with worker_engine.begin() as conn:
            claim = queue.claim_next(conn, f"doomed-{attempt}", 30)
        assert claim.attempt == attempt
        expire(owner_engine, job_id)
    assert nothing_left_to_claim(worker_engine)

    job = job_row(owner_engine, job_id)
    assert (job["status"], job["attempt"]) == ("dead_letter", 3)
    rows = usage_rows(owner_engine, job_id)
    assert [r["attempt"] for r in rows] == [1, 2, 3]
    for attempt, row in enumerate(rows, start=1):
        assert_unknown_usage(row, attempt)
    assert nothing_left_to_claim(worker_engine)
    assert len(usage_rows(owner_engine, job_id)) == 3


def test_concurrent_recovery_records_the_abandoned_attempt_once(
    alice, ids, worker_engine, owner_engine
):
    job_id, _claim = claim_job(alice, ids, worker_engine)
    expire(owner_engine, job_id)
    barrier = threading.Barrier(8)
    claims: list = []

    def recover(index: int) -> None:
        barrier.wait()
        with worker_engine.begin() as conn:
            claims.append(queue.claim_next(conn, f"racer-{index}", 30))

    threads = [threading.Thread(target=recover, args=(i,), daemon=True) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    winners = [c for c in claims if c is not None]
    assert len(claims) == 8 and len(winners) == 1 and winners[0].attempt == 2
    (abandoned,) = usage_rows(owner_engine, job_id)
    assert_unknown_usage(abandoned, 1)
    assert scalar(owner_engine,
                  "SELECT count(*) FROM audit_events WHERE job_id = :j"
                  " AND action = 'job.lease_expired'", j=job_id) == 1


def test_a_finished_attempt_is_never_recorded_as_abandoned(alice, ids, worker_engine, owner_engine):
    job_id, claim = claim_job(alice, ids, worker_engine)
    assert fail(worker_engine, ids, claim) == "retry_wait"
    with worker_engine.begin() as conn:
        second = queue.claim_next(conn, "second", 30)
    assert second.attempt == 2
    assert [(u["attempt"], u["usage_source"]) for u in usage_rows(owner_engine, job_id)] == [
        (1, "worker_measured")]


def test_abandoned_usage_is_tenant_isolated_and_append_only(
    alice, bob, ids, app_engine, worker_engine, owner_engine
):
    job_id, _claim = claim_job(alice, ids, worker_engine)
    expire(owner_engine, job_id)
    with worker_engine.begin() as conn:
        queue.claim_next(conn, "replacement", 30)

    own = alice.get(f"/api/v1/orgs/{ids['org_a']}/jobs/{job_id}/usage").json()["items"]
    assert [(u["attempt"], u["outcome"]) for u in own] == [(1, "abandoned")]
    assert own[0]["duration_ms"] is None and own[0]["resources_null_reason"] == UNKNOWN
    # The other tenant sees nothing, by API and by database policy.
    assert bob.get(f"/api/v1/orgs/{ids['org_b']}/usage-events").json()["items"] == []
    assert bob.get(f"/api/v1/orgs/{ids['org_a']}/jobs/{job_id}/usage").status_code == 404
    with tenant_tx(app_engine, org_id=ids["org_b"]) as conn:
        assert conn.execute(text("SELECT count(*) FROM usage_events")).scalar() == 0
    with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
        assert conn.execute(text("SELECT count(*) FROM usage_events")).scalar() == 1

    # Runtime roles cannot rewrite or remove the record.
    for statement in ("UPDATE usage_events SET duration_ms = 0", "DELETE FROM usage_events"):
        with pytest.raises(ProgrammingError):
            with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
                conn.execute(text(statement))
    assert_unknown_usage(usage_rows(owner_engine, job_id)[0], 1)
