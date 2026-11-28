"""Review probes: expected to fail until queue findings are fixed.
Run from repository root with the project Python and a local DB running.
Uses its own disposable database; no application data is modified.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tests' / 'backend'))
import conftest
conftest.TEST_DB = 'glowlabs_review_20261127'
pytest_plugins = ['conftest']
import pytest
from sqlalchemy import text
from conftest import submit, job_row, scalar
from glowlabs.db.engine import tenant_tx
from glowlabs.jobs import queue


def claim_job(alice, ids, worker_engine):
    job_id = submit(alice, ids['org_a'], ids['brand_a']).json()['id']
    with worker_engine.begin() as conn:
        claim = queue.claim_next(conn, 'review-worker', 30)
    return job_id, claim


def test_expired_lease_cannot_be_renewed(alice, ids, worker_engine, owner_engine):
    job_id, claim = claim_job(alice, ids, worker_engine)
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id=:j"), {'j':job_id})
    with pytest.raises(queue.StaleLeaseError):
        with tenant_tx(worker_engine, org_id=ids['org_a']) as conn:
            queue.heartbeat(conn, claim, 30)


def test_cancellation_wins_over_retryable_failure(alice, ids, worker_engine, owner_engine):
    job_id, claim = claim_job(alice, ids, worker_engine)
    response = alice.post(f"/api/v1/orgs/{ids['org_a']}/jobs/{job_id}/cancel")
    assert response.status_code == 200
    with tenant_tx(worker_engine, org_id=ids['org_a']) as conn:
        queue.fail_attempt(conn, claim, error={'code':'attempt_timeout'}, retryable=True,
                           retry_delay_seconds=0, usage=queue.Usage(outcome='failed', resources_null_reason='review_probe'))
    assert job_row(owner_engine, job_id)['status'] == 'cancelled'


def test_expired_attempt_has_unknown_usage_record(alice, ids, worker_engine, owner_engine):
    job_id, claim = claim_job(alice, ids, worker_engine)
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id=:j"), {'j':job_id})
    with worker_engine.begin() as conn:
        recovered = queue.claim_next(conn, 'replacement', 30)
    assert recovered.attempt == 2
    assert scalar(owner_engine, 'SELECT count(*) FROM usage_events WHERE job_id=:j AND attempt=1', j=job_id) == 1
