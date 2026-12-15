"""The historical Instagram import through the API with the built-in Meta mock
and a real worker (handler child process included): paging, checkpoint and
resume, deduplication, interruption, rate limits, revoked access,
cancellation and coverage. No request ever leaves the machine."""

import threading
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from conftest import ApiClient, handler_command, job_row, scalar, wait_for
from glowlabs.domain.instagram_history import parse_timestamp
from glowlabs.integrations.meta.mock import HISTORY_MEDIA
from glowlabs.worker.main import Worker
from test_instagram_connection_api import base, connect, count, rows, run_worker, start_sync, status

FINAL = ("paused", "completed", "cancelled", "failed")


def start_import(client, ids, expect=201, **body):
    response = client.post(base(ids) + "/history", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def history(client, ids, **kw):
    response = client.get(base(ids, **kw) + "/history")
    assert response.status_code == 200, response.text
    return response.json()


def drain(client, ids, settings, worker_engine, until=FINAL, timeout=30.0, worker=None):
    """Run the worker until the import reaches one of ``until``."""
    worker = worker or Worker(settings, worker_engine)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        worker.run_once()
        current = history(client, ids)["import"]
        if current and current["status"] in until:
            return current
        time.sleep(0.05)
    raise AssertionError(f"import still {history(client, ids)['import']['status']}")


def media_ids(owner_engine):
    return [r["ig_media_id"] for r in rows(owner_engine, "SELECT ig_media_id FROM instagram_media")]


def old_media() -> int:
    cutoff = datetime.now(UTC) - timedelta(days=730)
    return sum(1 for m in HISTORY_MEDIA if parse_timestamp(m["timestamp"]) < cutoff)


def test_an_import_reads_the_whole_history_page_by_page(malice, ids, meta_settings, owner_engine, worker_engine):
    connect(malice, ids, meta_settings, code="mock-code-history")
    assert history(malice, ids)["coverage"]["gaps"] == [{"code": "never_imported", "count": None}]
    started = start_import(malice, ids)
    assert started["already_running"] is False and started["import"]["status"] == "queued"
    assert started["import"]["item_limit"] == 2000 and started["import"]["page_size"] == 25
    again = start_import(malice, ids, expect=200)
    assert again["already_running"] is True and again["import"]["id"] == started["import"]["id"]
    done = drain(malice, ids, meta_settings, worker_engine)
    assert (done["status"], done["exhausted"], done["pages_done"], done["items_seen"], done["items_new"]) == (
        "completed", True, 6, 137, 137)
    assert (done["provider_media_count"], done["progress_percent"], done["resumable"]) == (140, 100, False)
    assert done["job_status"] == "succeeded" and done["finished_at"] and done["runs"] == 1
    assert done["oldest_posted_at"].startswith("2023-12-18") and done["newest_posted_at"].startswith("2026-12-10")
    assert count(owner_engine, "instagram_media") == 137 and len(set(media_ids(owner_engine))) == 137

    coverage = history(malice, ids)["coverage"]
    assert coverage["stored_total"] == 137 and coverage["provider_media_count"] == 140
    assert coverage["by_product_type"] == {"FEED": 91, "REELS": 46}
    gaps = {g["code"]: g["count"] for g in coverage["gaps"]}
    assert gaps["provider_count_mismatch"] == 3 and "not_exhausted" not in gaps
    assert gaps.get("insights_older_than_retention", 0) == old_media()
    unavailable = {(u["metric"], u["reason"]): u["count"] for u in coverage["unavailable"]}
    assert unavailable[("like_count", "not_returned_by_api")] == 14
    assert [(u["metric"], u["reason"]) for u in coverage["unavailable"]] == sorted(unavailable)

    page = malice.get(base(ids) + "/media", params={"limit": 100, "offset": 100}).json()
    assert page["total"] == 137 and len(page["items"]) == 37
    assert malice.get(base(ids) + "/media").json()["items"][0]["ig_media_id"] == HISTORY_MEDIA[0]["id"]
    assert malice.get(base(ids) + "/media", params={"limit": 101}).status_code == 422
    job_id = done["job_id"]
    result = malice.get(f"/api/v1/orgs/{ids['org_a']}/jobs/{job_id}/result").json()
    assert result["schema_version"] == "instagram_history.v1" and result["result"]["items"] == 137
    assert "mock-token" not in repr(rows(owner_engine, "SELECT input, error FROM jobs"))
    assert "mock-token" not in repr(rows(owner_engine, "SELECT data FROM audit_events"))

    # A quick sync afterwards refreshes the newest media and deletes nothing.
    start_sync(malice, ids)
    run_worker(meta_settings, worker_engine)
    assert count(owner_engine, "instagram_media") == 137
    # Running it again from scratch adds nothing: every media id is stored once.
    restarted = start_import(malice, ids, restart=True)["import"]
    assert restarted["id"] != done["id"]
    again = drain(malice, ids, meta_settings, worker_engine)
    assert (again["items_new"], again["items_updated"], again["status"]) == (0, 137, "completed")
    assert count(owner_engine, "instagram_media") == 137


def test_the_item_limit_pauses_and_a_resume_continues_from_the_checkpoint(
        malice, ids, meta_settings, owner_engine, worker_engine):
    connect(malice, ids, meta_settings, code="mock-code-history")
    start_import(malice, ids, max_items=60)
    paused = drain(malice, ids, meta_settings, worker_engine)
    assert (paused["status"], paused["pause_reason"], paused["resumable"]) == ("paused", "item_limit", True)
    assert (paused["pages_done"], paused["run_items"], count(owner_engine, "instagram_media")) == (3, 60, 60)
    assert paused["progress_percent"] == round(100 * 60 / 140)
    assert {"code": "not_exhausted", "count": None} in history(malice, ids)["coverage"]["gaps"]
    resumed = start_import(malice, ids)["import"]
    assert resumed["id"] == paused["id"] and resumed["runs"] == 2 and resumed["run_items"] == 0
    assert resumed["item_limit"] == 2000  # the setting, not the previous run's limit
    done = drain(malice, ids, meta_settings, worker_engine)
    assert (done["status"], done["items_new"], done["exhausted"]) == ("completed", 137, True)
    # The second at the checkpoint is read again but what is stored of it is
    # passed over: nothing is stored or counted twice.
    assert done["items_updated"] == 0 and done["items_seen"] == 137
    assert count(owner_engine, "instagram_media") == 137 and len(set(media_ids(owner_engine))) == 137


def test_a_killed_attempt_resumes_without_losing_or_duplicating_media(
        malice, ids, meta_settings, owner_engine, worker_engine):
    connect(malice, ids, meta_settings, code="mock-code-history")
    job_id = start_import(malice, ids)["import"]["job_id"]
    crashing = Worker(meta_settings, worker_engine, handler_command=handler_command("history_crash_handler.py", 2))
    assert crashing.run_once()
    waiting = history(malice, ids)["import"]
    assert (waiting["status"], waiting["error_code"], waiting["pages_done"]) == ("waiting", "handler_crashed", 2)
    assert job_row(owner_engine, job_id)["status"] == "retry_wait"
    assert media_ids(owner_engine) == [m["id"] for m in HISTORY_MEDIA[:50]]
    done = drain(malice, ids, meta_settings, worker_engine)
    assert (done["status"], done["items_new"], done["items_updated"]) == ("completed", 137, 0)
    assert sorted(media_ids(owner_engine)) == sorted(m["id"] for m in HISTORY_MEDIA)
    assert job_row(owner_engine, job_id)["attempt"] == 2


def test_a_timed_out_attempt_keeps_its_pages(malice, ids, meta_settings, owner_engine, worker_engine):
    connect(malice, ids, meta_settings, code="mock-code-history-slow")
    start_import(malice, ids)
    impatient = meta_settings.model_copy(update={"instagram_history_attempt_timeout_seconds": 3})
    assert Worker(impatient, worker_engine).run_once()  # the handler is killed after a page or two
    waiting = history(malice, ids)["import"]
    assert waiting["status"] == "waiting" and waiting["error_code"] == "attempt_timeout"
    kept = count(owner_engine, "instagram_media")
    assert 0 < kept < 137 and kept == 25 * waiting["pages_done"]


def test_a_rate_limited_page_waits_and_then_completes(malice, ids, meta_settings, owner_engine, worker_engine):
    connect(malice, ids, meta_settings, code="mock-code-history-rate")
    start_import(malice, ids)
    worker = Worker(meta_settings, worker_engine)
    assert worker.run_once()
    waiting = history(malice, ids)["import"]
    assert (waiting["status"], waiting["error_code"], waiting["rate_limit_hits"]) == (
        "waiting", "meta_rate_limited", 1)
    assert waiting["job_status"] == "retry_wait" and count(owner_engine, "instagram_media") == 50
    job_id = waiting["job_id"]
    # The provider's minimum wait (1 s): the retry was scheduled with a delay
    # of at least 1 s, and the next attempt was not claimed before it.
    wait = scalar(owner_engine, "SELECT (data ->> 'retry_delay_seconds')::float FROM audit_events"
                  " WHERE job_id = :j AND action = 'job.retry_scheduled'", j=job_id)
    assert wait >= 1.0
    run_after = scalar(owner_engine, "SELECT run_after FROM jobs WHERE id = :j", j=job_id)
    done = drain(malice, ids, meta_settings, worker_engine, worker=worker)
    claimed = scalar(owner_engine, "SELECT created_at FROM audit_events WHERE job_id = :j"
                     " AND action = 'job.claimed' AND data ->> 'attempt' = '2'", j=job_id)
    assert claimed >= run_after
    assert (done["status"], done["rate_limit_hits"], done["items_new"]) == ("completed", 1, 137)


def test_revoked_access_fails_the_import_and_keeps_what_was_stored(
        malice, ids, meta_settings, owner_engine, worker_engine):
    connect(malice, ids, meta_settings, code="mock-code-history-revoked")
    start_import(malice, ids)
    failed = drain(malice, ids, meta_settings, worker_engine)
    assert (failed["status"], failed["error_code"], failed["resumable"]) == ("failed", "meta_token_invalid", False)
    body = status(malice, ids)
    assert body["status"] == "reauthorization_required" and body["last_error"] == "meta_token_invalid"
    assert scalar(owner_engine, "SELECT token_ciphertext FROM instagram_connections") is None
    assert count(owner_engine, "instagram_media") == 50
    response = malice.post(base(ids) + "/history", json={})
    assert response.status_code == 409 and response.json()["error"]["code"] == "instagram_not_connected"
    # Authorized again for the same account: the media stays and the import resumes.
    connect(malice, ids, meta_settings, code="mock-code-history")
    assert history(malice, ids)["import"]["resumable"] is True and count(owner_engine, "instagram_media") == 50
    resumed = start_import(malice, ids)["import"]
    assert resumed["id"] == failed["id"]
    assert drain(malice, ids, meta_settings, worker_engine)["status"] == "completed"
    assert count(owner_engine, "instagram_media") == 137


def test_cancelling_a_queued_import(malice, ids, meta_settings, owner_engine, worker_engine):
    connect(malice, ids, meta_settings, code="mock-code-history")
    job_id = start_import(malice, ids)["import"]["job_id"]
    cancelled = malice.post(base(ids) + "/history/cancel")
    assert cancelled.status_code == 200
    body = cancelled.json()["import"]
    assert (body["status"], body["resumable"], body["job_status"]) == ("cancelled", True, "cancelled")
    assert Worker(meta_settings, worker_engine).run_once() is False
    again = malice.post(base(ids) + "/history/cancel")
    assert again.status_code == 409 and again.json()["error"]["code"] == "import_not_active"
    assert start_import(malice, ids)["import"]["runs"] == 2
    assert drain(malice, ids, meta_settings, worker_engine)["status"] == "completed"
    assert job_row(owner_engine, job_id)["status"] == "cancelled"


def test_cancelling_a_running_import_keeps_its_pages(malice, ids, meta_settings, owner_engine, worker_engine):
    connect(malice, ids, meta_settings, code="mock-code-history-slow")
    start_import(malice, ids)
    worker = Worker(meta_settings, worker_engine, lease_seconds=3, heartbeat_interval=0.2)
    thread = threading.Thread(target=worker.run_once, daemon=True)
    thread.start()
    wait_for(lambda: history(malice, ids)["import"]["pages_done"] >= 1, timeout=20)
    assert malice.post(base(ids) + "/history/cancel").status_code == 200
    thread.join(timeout=20)
    assert not thread.is_alive()
    cancelled = history(malice, ids)["import"]
    assert (cancelled["status"], cancelled["resumable"]) == ("cancelled", True)
    kept = count(owner_engine, "instagram_media")
    assert kept == 25 * cancelled["pages_done"] and 0 < kept < 137
    resumed = start_import(malice, ids)["import"]
    assert resumed["id"] == cancelled["id"]
    assert drain(malice, ids, meta_settings, worker_engine, timeout=40)["status"] == "completed"
    assert count(owner_engine, "instagram_media") == 137


def test_preconditions_roles_and_tenants(malice, mbob, alice, meta_app, ids, meta_settings, owner_engine):
    response = malice.post(base(ids) + "/history", json={})
    assert response.status_code == 409 and response.json()["error"]["code"] == "instagram_not_connected"
    assert alice.post(base(ids) + "/history", json={}).json()["error"]["code"] == "meta_not_configured"
    connect(malice, ids, meta_settings, code="mock-code-history")
    for bad in ({"max_items": 0}, {"max_items": 10001}, {"restart": "maybe"}, {"other": 1}):
        assert malice.post(base(ids) + "/history", json=bad).status_code == 422
    viewer = ApiClient(meta_app, "viewer@aurora.test")
    assert viewer.post(base(ids) + "/history", json={}).status_code == 403
    assert viewer.post(base(ids) + "/history/cancel").status_code == 403
    assert history(viewer, ids)["import"] is None
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE instagram_connections SET source = 'live'"))
    response = malice.post(base(ids) + "/history", json={})
    assert response.status_code == 409 and response.json()["error"]["code"] == "meta_mode_mismatch"
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE instagram_connections SET source = 'mock'"))
    start_import(malice, ids)
    for path in ("/history", "/media"):
        assert mbob.get(base(ids, org="org_b") + path).status_code == 404
        assert mbob.get(base(ids) + path).status_code == 404
    assert mbob.post(base(ids, org="org_b") + "/history/cancel").status_code == 404
    other = history(mbob, ids, org="org_b", brand="brand_b")
    assert other["import"] is None and other["coverage"]["stored_total"] == 0
    assert {r["organization_id"] for r in rows(owner_engine, "SELECT organization_id FROM instagram_imports")} \
        == {ids["org_a"]}
    # One active import per connection, enforced by the database too.
    assert scalar(owner_engine, "SELECT count(*) FROM instagram_imports") == 1
    assert start_import(malice, ids, expect=200, restart=True)["already_running"] is True


def test_missing_permission_and_disconnect(malice, ids, meta_settings, owner_engine, worker_engine):
    connect(malice, ids, meta_settings, code="mock-code-basic")
    start_sync(malice, ids)
    run_worker(meta_settings, worker_engine)
    gaps = history(malice, ids)["coverage"]["gaps"]
    assert gaps[0] == {"code": "never_imported", "count": None}
    assert {"code": "insights_permission_not_granted", "count": 3} in gaps
    job_id = start_import(malice, ids)["import"]["job_id"]
    assert malice.post(base(ids) + "/disconnect").status_code == 200
    assert count(owner_engine, "instagram_imports") == 0 and count(owner_engine, "instagram_media") == 0
    assert job_row(owner_engine, job_id)["status"] == "cancelled"
    assert history(malice, ids)["import"] is None
