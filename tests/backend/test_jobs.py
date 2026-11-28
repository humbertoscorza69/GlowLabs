"""Job submission, idempotency, the deterministic result, audit and usage."""

import threading
import uuid

from sqlalchemy import text

from conftest import job_row, scalar, submit
from glowlabs.domain.snapshot import SCHEMA_VERSION, build_snapshot, sha256_hex
from glowlabs.worker.main import Worker


def _events(owner_engine, job_id) -> list[str]:
    with owner_engine.connect() as conn:
        return list(
            conn.execute(
                text("SELECT action FROM audit_events WHERE job_id = :j ORDER BY created_at, id"),
                {"j": job_id},
            ).scalars()
        )


def test_duplicate_submission_creates_one_job(alice, ids, owner_engine):
    key = uuid.uuid4().hex
    first = submit(alice, ids["org_a"], ids["brand_a"], key)
    second = submit(alice, ids["org_a"], ids["brand_a"], key)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["idempotent_replay"] is False
    assert second.json()["idempotent_replay"] is True
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 1
    assert _events(owner_engine, first.json()["id"]) == ["job.submitted"]


def test_concurrent_duplicate_submissions_create_one_job(client_for, ids, owner_engine):
    key = uuid.uuid4().hex
    clients = [client_for("owner@aurora.test") for _ in range(8)]
    barrier = threading.Barrier(len(clients))
    responses = []

    def go(client):
        barrier.wait()
        responses.append(submit(client, ids["org_a"], ids["brand_a"], key))

    threads = [threading.Thread(target=go, args=(c,)) for c in clients]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(r.status_code for r in responses) == [200] * 7 + [201]
    assert len({r.json()["id"] for r in responses}) == 1
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 1
    assert scalar(owner_engine, "SELECT count(*) FROM audit_events WHERE action = 'job.submitted'") == 1


def test_duplicate_submission_after_completion_has_no_second_effect(
    alice, ids, owner_engine, settings, worker_engine
):
    key = uuid.uuid4().hex
    job_id = submit(alice, ids["org_a"], ids["brand_a"], key).json()["id"]
    worker = Worker(settings, worker_engine)
    assert worker.run_once()
    replay = submit(alice, ids["org_a"], ids["brand_a"], key)
    assert replay.status_code == 200 and replay.json()["status"] == "succeeded"
    assert worker.run_once() is False  # nothing new to run
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 1
    assert scalar(owner_engine, "SELECT count(*) FROM usage_events") == 1
    assert job_row(owner_engine, job_id)["attempt"] == 1


def test_reusing_a_key_for_a_different_request_is_a_conflict(alice, ids, owner_engine):
    key = uuid.uuid4().hex
    assert submit(alice, ids["org_a"], ids["brand_a"], key).status_code == 201
    other = submit(alice, ids["org_a"], ids["brands"]["nido-yoga"], key)
    assert other.status_code == 409
    assert other.json()["error"]["code"] == "idempotency_key_reused"
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 1


def test_idempotency_key_is_required(alice, ids):
    response = alice.post(
        f"/api/v1/orgs/{ids['org_a']}/jobs",
        json={"kind": "brand_snapshot", "brand_id": str(ids["brand_a"])},
    )
    assert response.status_code == 422


def test_only_known_job_kinds_are_accepted(alice, ids):
    response = alice.post(
        f"/api/v1/orgs/{ids['org_a']}/jobs",
        json={"kind": "run_shell", "brand_id": str(ids["brand_a"])},
        headers={"Idempotency-Key": uuid.uuid4().hex},
    )
    assert response.status_code == 422


def test_job_runs_to_a_deterministic_versioned_result(alice, ids, owner_engine, settings, worker_engine):
    org_a = ids["org_a"]
    first = submit(alice, org_a, ids["brand_a"]).json()["id"]
    second = submit(alice, org_a, ids["brand_a"]).json()["id"]
    worker = Worker(settings, worker_engine)
    assert worker.run_once() and worker.run_once()

    job = alice.get(f"/api/v1/orgs/{org_a}/jobs/{first}").json()
    assert (job["status"], job["progress"], job["attempt"], job["error"]) == ("succeeded", 100, 1, None)

    r1 = alice.get(f"/api/v1/orgs/{org_a}/jobs/{first}/result").json()
    r2 = alice.get(f"/api/v1/orgs/{org_a}/jobs/{second}/result").json()
    assert r1["schema_version"] == r1["result"]["schema_version"] == SCHEMA_VERSION
    assert r1["result_hash"] == sha256_hex(r1["result"])
    # Two independent runs over the same brand data: identical result.
    assert r1["result"] == r2["result"] and r1["result_hash"] == r2["result_hash"]

    brand = alice.get(f"/api/v1/orgs/{org_a}/brands/{ids['brand_a']}").json()
    assert r1["result"] == build_snapshot(brand)
    assert r1["result"]["brand"]["profile"]["name"] == "Café Lumen"
    assert r1["result"]["validation"]["status"] == "valid"


def test_result_reflects_validation_issues(alice, ids, settings, worker_engine):
    org_a, brand = ids["org_a"], ids["brands"]["nido-yoga"]
    job_id = submit(alice, org_a, brand).json()["id"]
    assert Worker(settings, worker_engine).run_once()
    result = alice.get(f"/api/v1/orgs/{org_a}/jobs/{job_id}/result").json()["result"]
    assert result["validation"]["status"] == "valid_with_warnings"
    assert {"field": "description", "code": "recommended_missing", "severity": "warning"} in (
        result["validation"]["issues"]
    )
    assert result["brand"]["profile"]["instagram_handle"] == "nido.yoga"


def test_result_changes_when_the_brand_changes(alice, ids, settings, worker_engine):
    org_a, brand = ids["org_a"], ids["brand_a"]
    worker = Worker(settings, worker_engine)
    before = submit(alice, org_a, brand).json()["id"]
    assert worker.run_once()
    assert alice.patch(f"/api/v1/orgs/{org_a}/brands/{brand}",
                       json={"version": 1, "industry": "Bakery"}).status_code == 200
    after = submit(alice, org_a, brand).json()["id"]
    assert worker.run_once()
    h1 = alice.get(f"/api/v1/orgs/{org_a}/jobs/{before}/result").json()
    h2 = alice.get(f"/api/v1/orgs/{org_a}/jobs/{after}/result").json()
    assert h1["result_hash"] != h2["result_hash"]
    assert h2["result"]["brand"]["version"] == 2


def test_audit_trail_of_a_successful_job(alice, ids, owner_engine, settings, worker_engine):
    org_a = ids["org_a"]
    job_id = submit(alice, org_a, ids["brand_a"]).json()["id"]
    assert Worker(settings, worker_engine, worker_id="w-audit").run_once()
    events = alice.get(f"/api/v1/orgs/{org_a}/jobs/{job_id}/events").json()["items"]
    assert [e["action"] for e in events] == ["job.submitted", "job.claimed", "job.succeeded"]
    assert events[0]["actor_label"] == "owner@aurora.test"
    assert events[1]["actor_label"] == events[2]["actor_label"] == "worker:w-audit"
    assert events[2]["data"]["result_hash"]


def test_usage_record_measures_what_it_can_and_nulls_the_rest(alice, ids, settings, worker_engine):
    org_a = ids["org_a"]
    job_id = submit(alice, org_a, ids["brand_a"]).json()["id"]
    assert Worker(settings, worker_engine).run_once()
    (usage,) = alice.get(f"/api/v1/orgs/{org_a}/jobs/{job_id}/usage").json()["items"]

    # Measured.
    assert usage["usage_source"] == "worker_measured"
    assert usage["outcome"] == "succeeded" and usage["attempt"] == 1
    assert usage["duration_ms"] > 0
    assert usage["cpu_user_ms"] is not None and usage["cpu_system_ms"] is not None
    assert usage["peak_memory_bytes"] > 1_000_000
    assert usage["resources_null_reason"] is None

    # Unknown stays unknown: null plus a reason, never zero.
    for field in ("provider", "model", "input_tokens", "output_tokens",
                  "cost_amount", "cost_currency", "cost_kind"):
        assert usage[field] is None, field
    assert usage["tokens_null_reason"] == "no_ai_invocation"
    assert usage["cost_null_reason"] == "local_compute_not_metered"

    listed = alice.get(f"/api/v1/orgs/{org_a}/usage-events").json()["items"]
    assert [u["id"] for u in listed] == [usage["id"]]


def test_database_rejects_usage_with_unexplained_unknowns(owner_engine, ids, alice):
    import pytest
    from sqlalchemy.exc import IntegrityError

    job_id = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    with pytest.raises(IntegrityError, match="usage_cost_known_or_reason"):
        with owner_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO usage_events (organization_id, job_id, attempt, kind, outcome,"
                    " usage_source, tokens_null_reason, resources_null_reason)"
                    " VALUES (:o, :j, 1, 'job_attempt', 'x', 'test', 'r', 'r')"
                ),
                {"o": ids["org_a"], "j": job_id},
            )


def test_brand_crud_and_optimistic_concurrency(alice, ids):
    org_a = ids["org_a"]
    created = alice.post(f"/api/v1/orgs/{org_a}/brands", json={"name": "New Brand", "slug": "new-brand"})
    assert created.status_code == 201
    brand = created.json()
    duplicate = alice.post(f"/api/v1/orgs/{org_a}/brands", json={"name": "Again", "slug": "new-brand"})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["details"] == [{"field": "slug", "code": "already_exists"}]
    invalid = alice.post(f"/api/v1/orgs/{org_a}/brands", json={"name": "", "slug": "Bad Slug"})
    assert invalid.status_code == 422
    assert {d["field"] for d in invalid.json()["error"]["details"]} == {"name", "slug"}

    url = f"/api/v1/orgs/{org_a}/brands/{brand['id']}"
    assert alice.patch(url, json={"version": 1, "industry": "Retail"}).json()["version"] == 2
    stale = alice.patch(url, json={"version": 1, "industry": "Other"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "version_conflict"
