"""Regressions for the independent review of the client link and history
import: lock order between the worker's page transaction and the agency's
cancel / disconnect, a stale attempt deleting a newer token, and an account
change stopping the old account's import."""

import hashlib
import threading

import pytest
from sqlalchemy import text

from conftest import job_row, scalar
from glowlabs.db.engine import tenant_tx
from glowlabs.domain import instagram_history as h
from glowlabs.instagram import history_store, store
from glowlabs.integrations.meta.mock import HISTORY_ACCOUNT, MockMeta
from glowlabs.jobs import queue
from test_instagram_connection_api import base, connect, count, start_sync, status
from test_instagram_history import start_import

IG = HISTORY_ACCOUNT["id"]


def first_page() -> dict:
    pages: list[dict] = []
    h.run_history(MockMeta(dialog_url="", redirect_uri=""), "mock-token-history", IG,
                  ["instagram_basic"], None, 5, 5, pages.append)
    return pages[0]


def claimed_import(malice, ids, meta_settings, worker_engine):
    connect(malice, ids, meta_settings, code="mock-code-history")
    start_import(malice, ids)
    with worker_engine.begin() as conn:
        claim = queue.claim_next(conn, "review-test", 60)
    with tenant_tx(worker_engine, org_id=claim.organization_id) as conn:
        history_store.mark_running(conn, job_id=claim.job_id)
    return claim


@pytest.mark.parametrize("action", ["/history/cancel", "/disconnect"])
def test_cancel_or_disconnect_while_a_page_is_being_stored(
        action, malice, ids, meta_settings, worker_engine, owner_engine):
    """Finding 2: the page transaction holds the job (lease guard) and then
    needs the connection; cancel and disconnect used to hold the connection
    and then need the job: a deadlock (40P01) after one second."""
    claim = claimed_import(malice, ids, meta_settings, worker_engine)
    page = first_page()
    holding, proceed = threading.Event(), threading.Event()
    outcome: dict = {}

    def page_transaction():
        try:
            with tenant_tx(worker_engine, org_id=claim.organization_id) as conn:
                queue.report_progress(conn, claim, 0, "history")  # job row locked
                holding.set()
                proceed.wait(10)
                outcome["stored"] = history_store.store_page(
                    conn, org_id=claim.organization_id, job_id=claim.job_id, ig_user_id=IG, page=page)
        except Exception as exc:  # noqa: BLE001
            outcome["error"] = exc

    def agency():
        outcome["response"] = malice.post(base(ids) + action)

    worker = threading.Thread(target=page_transaction)
    worker.start()
    assert holding.wait(10)
    member = threading.Thread(target=agency)
    member.start()
    threading.Event().wait(1.5)  # the agency's request is now waiting; PG's deadlock_timeout is 1 s
    proceed.set()
    worker.join(20)
    member.join(20)
    assert "error" not in outcome, repr(outcome.get("error"))
    assert outcome["response"].status_code == 200, outcome["response"].text
    assert outcome["stored"]["stored"] == 5
    assert job_row(owner_engine, claim.job_id)["status"] == "cancel_requested"
    if action == "/disconnect":
        assert count(owner_engine, "instagram_media") == 0 and count(owner_engine, "instagram_imports") == 0


def _ref(owner_engine) -> str:
    raw = scalar(owner_engine, "SELECT token_ciphertext FROM instagram_connections")
    return hashlib.sha256(bytes(raw)).hexdigest()


def test_a_stale_import_attempt_does_not_delete_a_newer_token(
        malice, ids, meta_settings, worker_engine, owner_engine):
    """Finding 6: the attempt read token T1; the same account was authorized
    again (T2) while it ran; T1 is then refused. T2 must stay."""
    claim = claimed_import(malice, ids, meta_settings, worker_engine)
    old = _ref(owner_engine)
    connect(malice, ids, meta_settings, code="mock-code-history")  # T2, same account
    assert _ref(owner_engine) != old
    with tenant_tx(worker_engine, org_id=claim.organization_id) as conn:
        history_store.record_attempt_end(conn, org_id=claim.organization_id, job_id=claim.job_id,
                                         status="failed", error_code="meta_token_invalid", token_ref=old)
    body = status(malice, ids)
    assert body["status"] == "connected" and body["last_error"] is None
    assert scalar(owner_engine, "SELECT token_ciphertext IS NOT NULL FROM instagram_connections") is True
    # The attempt that did read the current token still ends it.
    current = _ref(owner_engine)
    with tenant_tx(worker_engine, org_id=claim.organization_id) as conn:
        history_store.invalidate_token(conn, org_id=claim.organization_id, job_id=claim.job_id,
                                       connection_id=scalar(owner_engine, "SELECT id FROM instagram_connections"),
                                       token_ref=current)
    assert status(malice, ids)["status"] == "reauthorization_required"


def test_a_stale_quick_sync_attempt_does_not_delete_a_newer_token(
        malice, ids, meta_settings, worker_engine, owner_engine):
    connect(malice, ids, meta_settings)
    job_id = start_sync(malice, ids)
    old = _ref(owner_engine)
    connect(malice, ids, meta_settings)  # authorized again while the sync "ran"
    with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
        store.record_failure(conn, org_id=ids["org_a"], job_id=job_id, error_code="meta_token_invalid",
                             token_ref=old)
    assert status(malice, ids)["status"] == "connected"
    with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
        store.record_failure(conn, org_id=ids["org_a"], job_id=job_id, error_code="meta_token_invalid",
                             token_ref=_ref(owner_engine))
    assert status(malice, ids)["status"] == "reauthorization_required"


def test_a_member_switching_accounts_stops_the_old_accounts_import(
        malice, ids, meta_settings, worker_engine, owner_engine):
    """Finding 4: the old account's import rows were deleted under a job
    still queued or running."""
    connect(malice, ids, meta_settings, code="mock-code-history")
    job_id = start_import(malice, ids)["import"]["job_id"]
    connect(malice, ids, meta_settings, code="mock-code-ok")  # another account
    assert job_row(owner_engine, job_id)["status"] == "cancelled"
    assert count(owner_engine, "instagram_imports") == 0
    assert status(malice, ids)["username"] == "cafe.lumen.demo"
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM audit_events WHERE action = 'job.cancelled'"
                                 " AND job_id = :j"), {"j": job_id}).scalar() == 1
