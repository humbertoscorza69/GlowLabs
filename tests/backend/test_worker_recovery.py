"""Durability: restart, worker crash, bounded retries, stale-worker fencing,
competing workers and cancellation of real running work."""

import json
import subprocess
import sys
import threading
import time

import psutil
import pytest
from sqlalchemy import text

from conftest import HANDLERS, TEST_DB, handler_command, job_row, scalar, submit, wait_for
from glowlabs.db.engine import make_engine, tenant_tx
from glowlabs.jobs import queue
from glowlabs.jobs.queue import StaleLeaseError, Usage
from glowlabs.worker.main import Worker
from glowlabs.worker.runner import kill_process_tree

RESULT = {"schema_version": "brand_snapshot.v1", "brand": {}, "validation": {},
          "completeness": {}, "profile_hash": "x"}


def _actions(owner_engine, job_id) -> list[str]:
    with owner_engine.connect() as conn:
        return list(conn.execute(
            text("SELECT action FROM audit_events WHERE job_id = :j ORDER BY created_at, id"),
            {"j": job_id},
        ).scalars())


def _read_pids(pid_file) -> dict:
    return wait_for(lambda: json.loads(pid_file.read_text()) if pid_file.exists()
                    and pid_file.stat().st_size else None)


def _in_thread(fn):
    thread = threading.Thread(target=fn, daemon=True)
    thread.start()
    return thread


# --- restart and crash recovery ----------------------------------------------


def test_queued_job_survives_a_full_restart(alice, ids, settings, owner_engine):
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    # "Restart": nothing in memory is reused. A brand-new engine and worker,
    # as after a reboot, find the job in the database.
    fresh_engine = make_engine(settings, "worker", TEST_DB)
    try:
        assert Worker(settings, fresh_engine).run_once()
    finally:
        fresh_engine.dispose()
    assert job_row(owner_engine, job_id)["status"] == "succeeded"


def test_job_recovers_after_the_worker_process_is_killed(
    alice, ids, settings, worker_engine, owner_engine, tmp_path
):
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    pid_file = tmp_path / "pids.json"
    crashing = subprocess.Popen(
        [sys.executable, "-X", "utf8", str(HANDLERS / "worker_proc.py"),
         TEST_DB, str(pid_file), "60", "2"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        pids = _read_pids(pid_file)
        assert job_row(owner_engine, job_id)["status"] == "running"
    finally:
        # Hard kill, no cleanup: worker and its handler die mid-job.
        kill_process_tree(crashing.pid)
    assert not psutil.pid_exists(pids["handler"])

    # Nothing was committed, and the job is still marked running (dead owner).
    orphan = job_row(owner_engine, job_id)
    assert (orphan["status"], orphan["attempt"], orphan["lease_owner"]) == ("running", 1, "crash-test-worker")
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0

    rescuer = Worker(settings, worker_engine, worker_id="rescuer")
    wait_for(rescuer.run_once, timeout=15)  # claimable once the 2 s lease expires

    job = job_row(owner_engine, job_id)
    assert (job["status"], job["attempt"], job["fencing_token"]) == ("succeeded", 2, 2)
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 1
    assert _actions(owner_engine, job_id) == [
        "job.submitted", "job.claimed", "job.lease_expired", "job.claimed", "job.succeeded"]
    # The crashed attempt is recorded as abandoned with unknown consumption
    # (review finding R3); the successful one was measured by its worker.
    with owner_engine.connect() as conn:
        usage = [tuple(r) for r in conn.execute(text(
            "SELECT attempt, outcome, usage_source, duration_ms FROM usage_events"
            " ORDER BY attempt"))]
    assert usage[0] == (1, "abandoned", "queue_recovery", None)
    assert usage[1][:3] == (2, "succeeded", "worker_measured") and usage[1][3] is not None
    assert len(usage) == 2


def test_recovery_after_crashes_is_bounded(alice, ids, worker_engine, owner_engine):
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    for attempt in (1, 2, 3):  # three workers claim and "die" (never heartbeat)
        with worker_engine.begin() as conn:
            claim = queue.claim_next(conn, f"doomed-{attempt}", 1)
        assert claim.attempt == attempt
        time.sleep(1.2)
    with worker_engine.begin() as conn:
        assert queue.claim_next(conn, "next", 1) is None  # exhausted: not handed out again
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["attempt"]) == ("dead_letter", 3)
    assert job["error"]["code"] == "attempts_exhausted"
    assert _actions(owner_engine, job_id)[-1] == "job.dead_lettered"


def test_failing_handler_is_retried_with_a_limit(alice, ids, settings, worker_engine, owner_engine):
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    worker = Worker(settings, worker_engine, handler_command=handler_command("crash_handler.py"))
    for _ in range(3):
        wait_for(worker.run_once, timeout=10)  # waits out the retry back-off
    assert worker.run_once() is False
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["attempt"]) == ("dead_letter", 3)
    assert job["error"]["code"] == "handler_crashed"
    assert _actions(owner_engine, job_id) == [
        "job.submitted", "job.claimed", "job.retry_scheduled", "job.claimed",
        "job.retry_scheduled", "job.claimed", "job.dead_lettered"]
    # One usage record per attempt, each with a measured duration.
    with owner_engine.connect() as conn:
        rows = conn.execute(text("SELECT attempt, outcome, duration_ms FROM usage_events ORDER BY attempt")).all()
    assert [(r.attempt, r.outcome) for r in rows] == [(1, "failed"), (2, "failed"), (3, "failed")]
    assert all(r.duration_ms > 0 for r in rows)
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0


def test_attempt_timeout_kills_the_handler(alice, ids, settings, worker_engine, owner_engine, tmp_path):
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    pid_file = tmp_path / "pids.json"
    impatient = settings.model_copy(update={"job_attempt_timeout_seconds": 1})
    worker = Worker(impatient, worker_engine,
                    handler_command=handler_command("slow_handler.py", pid_file, 60, 1))
    assert worker.run_once()
    pids = json.loads(pid_file.read_text())
    assert not psutil.pid_exists(pids["handler"]) and not psutil.pid_exists(pids["grandchild"])
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["error"]["code"]) == ("retry_wait", "attempt_timeout")


# --- stale workers --------------------------------------------------------------


def test_stale_worker_cannot_commit_after_losing_ownership(alice, ids, worker_engine, owner_engine):
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    org = ids["org_a"]
    with worker_engine.begin() as conn:
        stale = queue.claim_next(conn, "worker-a", 1)
    time.sleep(1.2)  # worker-a stalls past its lease
    with worker_engine.begin() as conn:
        current = queue.claim_next(conn, "worker-b", 30)
    assert (stale.fencing_token, current.fencing_token) == (1, 2)

    usage = Usage(outcome="succeeded", duration_ms=1, resources_null_reason="test")
    stale_writes = [
        lambda c: queue.complete(c, stale, RESULT, usage),
        lambda c: queue.heartbeat(c, stale, 30),
        lambda c: queue.report_progress(c, stale, 50, "x"),
        lambda c: queue.finish_cancelled(c, stale, usage, {}),
        lambda c: queue.fail_attempt(c, stale, error={"code": "x"}, retryable=True,
                                     retry_delay_seconds=0, usage=usage),
    ]
    for write in stale_writes:
        with pytest.raises(StaleLeaseError):
            with tenant_tx(worker_engine, org_id=org) as conn:
                write(conn)

    # The stale worker changed nothing at all.
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["lease_owner"], job["fencing_token"]) == ("running", "worker-b", 2)
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0
    # Only the queue's own record of the abandoned attempt 1 exists.
    assert scalar(
        owner_engine,
        "SELECT count(*) FROM usage_events WHERE usage_source <> 'queue_recovery'",
    ) == 0
    assert scalar(owner_engine, "SELECT count(*) FROM usage_events") == 1

    with tenant_tx(worker_engine, org_id=org) as conn:
        queue.complete(conn, current, RESULT, usage)
    with owner_engine.connect() as conn:
        result = conn.execute(text("SELECT attempt, fencing_token FROM job_results")).one()
    assert tuple(result) == (2, 2)

    # Even after the rightful owner finished, the stale worker stays locked out.
    with pytest.raises(StaleLeaseError):
        with tenant_tx(worker_engine, org_id=org) as conn:
            queue.complete(conn, stale, RESULT, usage)
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 1


def test_stalled_worker_result_is_discarded_end_to_end(
    alice, ids, settings, worker_engine, owner_engine, tmp_path
):
    """A real worker whose heartbeat stops (frozen process, network partition)
    finishes its handler late; by then another worker has done the job."""
    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    stalled = Worker(
        settings, worker_engine, worker_id="stalled", lease_seconds=1,
        heartbeat_interval=3600,  # never renews
        handler_command=handler_command("slow_handler.py", tmp_path / "p.json", 4, 0),
    )
    thread = _in_thread(stalled.run_once)
    wait_for(lambda: job_row(owner_engine, job_id)["lease_owner"] == "stalled")

    healthy = Worker(settings, worker_engine, worker_id="healthy")
    wait_for(healthy.run_once, timeout=10)
    assert job_row(owner_engine, job_id)["status"] == "succeeded"

    thread.join(timeout=20)
    assert not thread.is_alive()
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["attempt"], job["fencing_token"]) == ("succeeded", 2, 2)
    with owner_engine.connect() as conn:
        results = conn.execute(text("SELECT attempt FROM job_results")).scalars().all()
        usage_attempts = [tuple(r) for r in conn.execute(
            text("SELECT attempt, usage_source FROM usage_events ORDER BY attempt"))]
        succeeded_by = conn.execute(
            text("SELECT actor_label FROM audit_events WHERE action = 'job.succeeded'")).scalars().all()
    # The stalled worker wrote nothing; the queue recorded its attempt as abandoned.
    assert results == [2]
    assert usage_attempts == [(1, "queue_recovery"), (2, "worker_measured")]
    assert succeeded_by == ["worker:healthy"]


def test_competing_workers_run_each_job_exactly_once(alice, ids, settings, worker_engine, owner_engine):
    job_ids = [submit(alice, ids["org_a"], ids["brand_a"]).json()["id"] for _ in range(12)]

    def drain(name):
        worker = Worker(settings, worker_engine, worker_id=name)
        while worker.run_once():
            pass

    threads = [_in_thread(lambda n=n: drain(f"w{n}")) for n in range(3)]
    for thread in threads:
        thread.join(timeout=60)
    with owner_engine.connect() as conn:
        rows = conn.execute(text("SELECT status, attempt FROM jobs")).all()
        claims = conn.execute(
            text("SELECT job_id, count(*) FROM audit_events WHERE action = 'job.claimed' GROUP BY job_id")
        ).all()
    assert [tuple(r) for r in rows] == [("succeeded", 1)] * len(job_ids)
    assert sorted(c for _, c in claims) == [1] * len(job_ids)
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == len(job_ids)
    assert scalar(owner_engine, "SELECT count(*) FROM usage_events") == len(job_ids)


# --- cancellation ------------------------------------------------------------------


def test_cancelling_a_queued_job_prevents_it_from_running(alice, ids, settings, worker_engine, owner_engine):
    org_a = ids["org_a"]
    job_id = submit(alice, org_a, ids["brand_a"]).json()["id"]
    response = alice.post(f"/api/v1/orgs/{org_a}/jobs/{job_id}/cancel")
    assert response.json()["status"] == "cancelled"
    assert response.json()["cancel_outcome"] == "cancelled"
    assert Worker(settings, worker_engine).run_once() is False
    assert _actions(owner_engine, job_id) == ["job.submitted", "job.cancelled"]
    again = alice.post(f"/api/v1/orgs/{org_a}/jobs/{job_id}/cancel")
    assert again.status_code == 409 and again.json()["error"]["code"] == "job_not_cancellable"


def test_cancellation_kills_the_running_process_tree(
    alice, ids, settings, worker_engine, owner_engine, tmp_path
):
    org_a = ids["org_a"]
    job_id = submit(alice, org_a, ids["brand_a"]).json()["id"]
    pid_file = tmp_path / "pids.json"
    worker = Worker(
        settings, worker_engine, worker_id="w-cancel", lease_seconds=3, heartbeat_interval=0.2,
        handler_command=handler_command("slow_handler.py", pid_file, 120, 1),
    )
    thread = _in_thread(worker.run_once)
    pids = _read_pids(pid_file)
    assert psutil.pid_exists(pids["handler"]) and psutil.pid_exists(pids["grandchild"])
    wait_for(lambda: alice.get(f"/api/v1/orgs/{org_a}/jobs/{job_id}").json()["progress"] == 10)

    started = time.monotonic()
    response = alice.post(f"/api/v1/orgs/{org_a}/jobs/{job_id}/cancel")
    assert response.json()["status"] == "cancel_requested"
    # Asking twice is harmless.
    assert alice.post(f"/api/v1/orgs/{org_a}/jobs/{job_id}/cancel").json()["cancel_outcome"] == "already_requested"

    thread.join(timeout=20)
    assert not thread.is_alive()
    assert time.monotonic() - started < 10  # far less than the handler's 120 s

    # The actual work stopped: handler and the process it spawned are gone.
    assert not psutil.pid_exists(pids["handler"])
    assert not psutil.pid_exists(pids["grandchild"])

    job = alice.get(f"/api/v1/orgs/{org_a}/jobs/{job_id}").json()
    assert job["status"] == "cancelled" and job["finished_at"]
    assert alice.get(f"/api/v1/orgs/{org_a}/jobs/{job_id}/result").status_code == 404
    events = alice.get(f"/api/v1/orgs/{org_a}/jobs/{job_id}/events").json()["items"]
    assert [e["action"] for e in events] == [
        "job.submitted", "job.claimed", "job.cancel_requested", "job.cancelled"]
    assert events[-1]["data"]["process_tree_killed"] is True
    assert events[-1]["data"]["surviving_processes"] == 0
    # Accounting covered the whole tree: at least handler + grandchild.
    assert events[-1]["data"]["process_count"] >= 2
    (usage,) = alice.get(f"/api/v1/orgs/{org_a}/jobs/{job_id}/usage").json()["items"]
    assert usage["outcome"] == "cancelled" and usage["duration_ms"] > 0
    # A cancelled job is never picked up again.
    assert worker.run_once() is False


def test_cancel_requested_job_with_a_dead_worker_is_closed_by_the_queue(
    alice, ids, worker_engine, owner_engine
):
    org_a = ids["org_a"]
    job_id = submit(alice, org_a, ids["brand_a"]).json()["id"]
    with worker_engine.begin() as conn:
        queue.claim_next(conn, "dies-soon", 1)
    assert alice.post(f"/api/v1/orgs/{org_a}/jobs/{job_id}/cancel").json()["status"] == "cancel_requested"
    time.sleep(1.2)
    with worker_engine.begin() as conn:
        assert queue.claim_next(conn, "next", 30) is None
    assert job_row(owner_engine, job_id)["status"] == "cancelled"


def test_cancel_wins_over_a_result_that_was_ready(alice, ids, worker_engine, owner_engine):
    org_a = ids["org_a"]
    job_id = submit(alice, org_a, ids["brand_a"]).json()["id"]
    with worker_engine.begin() as conn:
        claim = queue.claim_next(conn, "w", 30)
    alice.post(f"/api/v1/orgs/{org_a}/jobs/{job_id}/cancel")
    usage = Usage(outcome="succeeded", duration_ms=1, resources_null_reason="test")
    with pytest.raises(StaleLeaseError):
        with tenant_tx(worker_engine, org_id=org_a) as conn:
            queue.complete(conn, claim, RESULT, usage)
    with tenant_tx(worker_engine, org_id=org_a) as conn:
        queue.finish_cancelled(conn, claim, usage, {})
    assert job_row(owner_engine, job_id)["status"] == "cancelled"
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0
