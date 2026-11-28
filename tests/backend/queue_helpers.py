"""Helpers shared by the queue review regression tests."""

from sqlalchemy import text

from conftest import submit
from glowlabs.db.engine import tenant_tx
from glowlabs.jobs import queue
from glowlabs.jobs.queue import Usage

RESULT = {"schema_version": "brand_snapshot.v1", "brand": {}, "validation": {},
          "completeness": {}, "profile_hash": "x"}
USAGE = Usage(outcome="failed", duration_ms=7, resources_null_reason="test")
UNKNOWN = "unknown_attempt_abandoned"


def claim_job(alice, ids, worker_engine, worker="review-worker", lease=30):
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    with worker_engine.begin() as conn:
        claim = queue.claim_next(conn, worker, lease)
    assert claim is not None and str(claim.job_id) == job_id
    return job_id, claim


def expire(owner_engine, job_id) -> None:
    with owner_engine.begin() as conn:
        conn.execute(
            text("UPDATE jobs SET lease_expires_at = clock_timestamp() - interval '1 second'"
                 " WHERE id = :j"),
            {"j": job_id},
        )


def cancel(alice, ids, job_id) -> str:
    response = alice.post(f"/api/v1/orgs/{ids['org_a']}/jobs/{job_id}/cancel")
    assert response.status_code == 200
    return response.json()["status"]


def usage_rows(owner_engine, job_id) -> list[dict]:
    with owner_engine.connect() as conn:
        return [dict(r) for r in conn.execute(
            text("SELECT * FROM usage_events WHERE job_id = :j ORDER BY attempt"), {"j": job_id}
        ).mappings()]


def audit_rows(owner_engine, job_id) -> list[dict]:
    with owner_engine.connect() as conn:
        return [dict(r) for r in conn.execute(
            text("SELECT action, data FROM audit_events WHERE job_id = :j ORDER BY created_at, id"),
            {"j": job_id},
        ).mappings()]


def fail(worker_engine, ids, claim, *, retryable=True, code="attempt_timeout") -> str:
    with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
        return queue.fail_attempt(
            conn, claim, error={"code": code, "retryable": retryable}, retryable=retryable,
            retry_delay_seconds=0, usage=USAGE,
        )


def nothing_left_to_claim(worker_engine) -> bool:
    with worker_engine.begin() as conn:
        return queue.claim_next(conn, "after", 30) is None


WRITES = {
    "heartbeat": lambda c, claim: queue.heartbeat(c, claim, 30),
    "progress": lambda c, claim: queue.report_progress(c, claim, 50, "x"),
    "complete": lambda c, claim: queue.complete(c, claim, RESULT, USAGE),
    "finish_cancelled": lambda c, claim: queue.finish_cancelled(c, claim, USAGE, {}),
    "fail_retryable": lambda c, claim: queue.fail_attempt(
        c, claim, error={"code": "x"}, retryable=True, retry_delay_seconds=0, usage=USAGE),
    "fail_final": lambda c, claim: queue.fail_attempt(
        c, claim, error={"code": "x"}, retryable=False, retry_delay_seconds=0, usage=USAGE),
}
