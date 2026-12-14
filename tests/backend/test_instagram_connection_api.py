"""The read-only Instagram connection through the API with the built-in Meta
mock and a real worker (its handler child process included). No request ever
leaves the machine."""

import hashlib
import uuid
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from account_helpers import add_user
from conftest import ApiClient, scalar
from glowlabs.db.engine import tenant_tx
from glowlabs.domain import instagram_sync
from glowlabs.instagram import store
from glowlabs.integrations.meta import crypto
from glowlabs.integrations.meta.mock import MockMeta
from glowlabs.worker.main import Worker

CALLBACK = "/api/v1/meta/oauth/callback"


def base(ids, org="org_a", brand="brand_a"):
    return f"/api/v1/orgs/{ids[org]}/brands/{ids[brand]}/instagram"


def start(client, ids, **kw):
    response = client.post(base(ids, **kw) + "/connect")
    assert response.status_code == 200, response.text
    return parse_qs(urlsplit(response.json()["authorization_url"]).query)["state"][0]


def callback(client, state=None, **params):
    if state is not None:
        params["state"] = state
    return client.get(CALLBACK, params=params, follow_redirects=False)


def where(response, settings, ids, outcome, brand="brand_a"):
    assert response.status_code == 303, response.text
    suffix = f"/brands/{ids[brand]}" if brand else "/brands"
    assert response.headers["location"] == f"{settings.web_base_url}{suffix}?instagram={outcome}"


def connect(client, ids, settings, code="mock-code-ok", outcome="connected"):
    state = start(client, ids)
    where(callback(client, state, code=code), settings, ids, outcome)
    return state


def status(client, ids, **kw):
    response = client.get(base(ids, **kw))
    assert response.status_code == 200, response.text
    return response.json()


def run_worker(settings, worker_engine):
    assert Worker(settings, worker_engine).run_once()


def start_sync(client, ids):
    response = client.post(base(ids) + "/sync")
    assert response.status_code == 201, response.text
    return response.json()["job_id"]


def job(client, ids, job_id, org="org_a"):
    response = client.get(f"/api/v1/orgs/{ids[org]}/jobs/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()


def synced(client, ids, settings, worker_engine):
    job_id = start_sync(client, ids)
    run_worker(settings, worker_engine)
    assert job(client, ids, job_id)["status"] == "succeeded"
    return job_id


def rows(owner_engine, sql, **params):
    with owner_engine.connect() as conn:
        return [dict(r) for r in conn.execute(text(sql), params).mappings()]


def audit(owner_engine, action=None):
    like = action or "instagram.%"
    return rows(owner_engine, "SELECT action, data::text AS data, organization_id FROM audit_events"
                " WHERE action LIKE :a ORDER BY created_at, id", a=like)


def count(owner_engine, table):
    return scalar(owner_engine, f"SELECT count(*) FROM {table}")


# --- not configured -------------------------------------------------------------------


def test_not_configured_installation(alice, ids):
    body = status(alice, ids)
    assert body["mode"] is None and body["status"] == "not_connected" and body["read_only"] is True
    response = alice.post(base(ids) + "/connect")
    assert response.status_code == 409 and response.json()["error"]["code"] == "meta_not_configured"
    assert alice.post(base(ids) + "/sync").status_code == 409
    assert alice.get("/api/v1/meta/mock/dialog").status_code == 404


# --- success and secrecy ----------------------------------------------------------------


def test_connecting_stores_an_encrypted_token_and_exposes_none(
        malice, ids, meta_settings, owner_engine):
    response = malice.post(base(ids) + "/connect")
    assert response.status_code == 200
    started = response.json()
    url = urlsplit(started["authorization_url"])
    assert url.path == "/api/v1/meta/mock/dialog" and started["mode"] == "mock"
    state = parse_qs(url.query)["state"][0]
    (row,) = rows(owner_engine, "SELECT state_digest, consumed_at, user_id,"
                  " expires_at - created_at AS ttl, brand_id FROM meta_oauth_states")
    assert row["state_digest"] != state and row["state_digest"] == hashlib.sha256(state.encode()).hexdigest()
    assert row["consumed_at"] is None and row["ttl"].total_seconds() <= 600
    assert row["user_id"] == ids["users"]["owner@aurora.test"] and row["brand_id"] == ids["brand_a"]
    assert state not in repr(rows(owner_engine, "SELECT * FROM meta_oauth_states"))

    where(callback(malice, state, code="mock-code-ok"), meta_settings, ids, "connected")
    response = malice.get(base(ids))
    body = response.json()
    assert (body["status"], body["username"], body["mode"], body["source"]) == (
        "connected", "cafe.lumen.demo", "mock", "mock")
    assert body["read_only"] is True and body["insights_permission"] is True
    assert {"instagram_basic", "instagram_manage_insights"} <= set(body["scopes"])
    for secret in ("token_ciphertext", "access_token", "mock-token"):
        assert secret not in response.text

    (conn_row,) = rows(owner_engine, "SELECT token_ciphertext, status FROM instagram_connections")
    stored = bytes(conn_row["token_ciphertext"])
    assert stored and b"mock-token" not in stored
    assert crypto.decrypt_token(meta_settings.meta_token_key, stored, org_id=ids["org_a"],
                                brand_id=ids["brand_a"]) == "mock-token-ok"
    actions = [a["action"] for a in audit(owner_engine)]
    assert actions == ["instagram.authorization_started", "instagram.connected"]
    for entry in audit(owner_engine):
        assert "mock-token" not in entry["data"] and state not in entry["data"]


def test_the_state_is_single_use(malice, ids, meta_settings, owner_engine):
    state = connect(malice, ids, meta_settings)
    before = rows(owner_engine, "SELECT * FROM instagram_connections")
    where(callback(malice, state, code="mock-code-ok"), meta_settings, ids, "invalid_state", brand=None)
    assert rows(owner_engine, "SELECT * FROM instagram_connections") == before
    assert len(audit(owner_engine, "instagram.connected")) == 1


def test_denied_consent(malice, ids, meta_settings, owner_engine):
    state = start(malice, ids)
    where(callback(malice, state, error="access_denied", error_reason="user_denied"),
          meta_settings, ids, "denied")
    assert count(owner_engine, "instagram_connections") == 0
    assert [a["action"] for a in audit(owner_engine, "instagram.consent_denied")] == ["instagram.consent_denied"]
    assert scalar(owner_engine, "SELECT consumed_at IS NOT NULL FROM meta_oauth_states") is True
    where(callback(malice, state, code="mock-code-ok"), meta_settings, ids, "invalid_state", brand=None)


def test_an_expired_state(malice, ids, meta_settings, owner_engine):
    state = start(malice, ids)
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE meta_oauth_states SET created_at = now() - interval '30 minutes',"
                          " expires_at = now() - interval '20 minutes'"))
    where(callback(malice, state, code="mock-code-ok"), meta_settings, ids, "expired_state")
    assert count(owner_engine, "instagram_connections") == 0
    assert scalar(owner_engine, "SELECT consumed_at IS NOT NULL FROM meta_oauth_states") is True


def test_garbage_and_missing_states(malice, ids, meta_settings, owner_engine):
    for state in ("garbage", "x" * 201, None):
        where(callback(malice, state, code="mock-code-ok"), meta_settings, ids, "invalid_state", brand=None)
    assert count(owner_engine, "instagram_connections") == 0


def test_no_session_goes_to_login_and_keeps_the_state(malice, meta_app, ids, meta_settings, owner_engine):
    state = start(malice, ids)
    response = callback(ApiClient(meta_app), state, code="mock-code-ok")
    assert response.status_code == 303 and response.headers["location"] == f"{meta_settings.web_base_url}/login"
    assert scalar(owner_engine, "SELECT consumed_at IS NULL FROM meta_oauth_states") is True
    where(callback(malice, state, code="mock-code-ok"), meta_settings, ids, "connected")


def test_a_role_lost_before_the_callback_is_forbidden(malice, ids, meta_settings, owner_engine):
    add_user(owner_engine, "second-owner@aurora.test", ids["org_a"], "owner")  # the last owner cannot be demoted
    state = start(malice, ids)
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE memberships SET role = 'viewer' WHERE user_id = :u"),
                     {"u": ids["users"]["owner@aurora.test"]})
    where(callback(malice, state, code="mock-code-ok"), meta_settings, ids, "forbidden", brand=None)
    assert count(owner_engine, "instagram_connections") == 0


def test_rejected_exchange_and_no_account(malice, ids, meta_settings, owner_engine):
    where(callback(malice, start(malice, ids), code="garbage"), meta_settings, ids, "failed")
    assert count(owner_engine, "instagram_connections") == 0
    (entry,) = audit(owner_engine, "instagram.connection_failed")
    assert "meta_request_rejected" in entry["data"]
    where(callback(malice, start(malice, ids), code="mock-code-none"), meta_settings, ids, "no_account")
    assert count(owner_engine, "instagram_connections") == 0
    assert len(audit(owner_engine, "instagram.connection_failed")) == 2


# --- tenants and roles --------------------------------------------------------------------


def test_another_member_or_tenant_cannot_use_a_state(malice, mbob, meta_app, ids, meta_settings, owner_engine):
    state = start(malice, ids)
    where(callback(mbob, state, code="mock-code-ok"), meta_settings, ids, "invalid_state", brand=None)
    editor = ApiClient(meta_app, "editor@aurora.test")
    where(callback(editor, state, code="mock-code-ok"), meta_settings, ids, "invalid_state", brand=None)
    assert count(owner_engine, "instagram_connections") == 0
    assert scalar(owner_engine, "SELECT consumed_at IS NULL FROM meta_oauth_states") is True  # not burned

    assert mbob.get(base(ids, org="org_b")).status_code == 404  # alice's brand under bob's org
    assert mbob.post(base(ids, org="org_b") + "/connect").status_code == 404
    assert mbob.get(base(ids)).status_code in (403, 404)

    where(callback(malice, state, code="mock-code-ok"), meta_settings, ids, "connected")
    for table in ("instagram_connections", "meta_oauth_states"):
        assert {r["organization_id"] for r in rows(owner_engine, f"SELECT organization_id FROM {table}")} \
            == {ids["org_a"]}
    assert status(mbob, ids, org="org_b", brand="brand_b")["status"] == "not_connected"


def test_every_row_belongs_to_the_tenant_that_made_it(malice, mbob, ids, meta_settings, owner_engine,
                                                      worker_engine):
    connect(malice, ids, meta_settings)
    connect(mbob, {**ids, "org_a": ids["org_b"], "brand_a": ids["brand_b"]}, meta_settings)
    synced(malice, ids, meta_settings, worker_engine)
    for table, org in (("instagram_connections", None), ("instagram_media", None), ("meta_oauth_states", None)):
        for r in rows(owner_engine, f"SELECT organization_id, brand_id FROM {table}"):
            expected = ids["brand_a"] if r["organization_id"] == ids["org_a"] else ids["brand_b"]
            assert r["brand_id"] == expected
    assert count(owner_engine, "instagram_media") == 3
    assert {r["organization_id"] for r in rows(owner_engine, "SELECT organization_id FROM instagram_media")} \
        == {ids["org_a"]}


def test_editors_sync_but_do_not_connect_and_viewers_only_read(malice, meta_app, ids, meta_settings,
                                                              worker_engine):
    editor, viewer = ApiClient(meta_app, "editor@aurora.test"), ApiClient(meta_app, "viewer@aurora.test")
    assert editor.post(base(ids) + "/connect").status_code == 403
    assert viewer.post(base(ids) + "/connect").status_code == 403
    connect(malice, ids, meta_settings)
    assert editor.post(base(ids) + "/disconnect").status_code == 403
    assert viewer.post(base(ids) + "/disconnect").status_code == 403
    assert viewer.post(base(ids) + "/sync").status_code == 403
    assert viewer.post(base(ids) + "/select-account", json={"ig_user_id": "1"}).status_code == 403
    synced(editor, ids, meta_settings, worker_engine)
    assert editor.get(base(ids) + "/media").status_code == 200
    assert status(viewer, ids)["status"] == "connected"
    assert len(viewer.get(base(ids) + "/media").json()["items"]) == 3


# --- accounts ---------------------------------------------------------------------------------


def test_two_accounts_need_a_choice(malice, ids, meta_settings):
    connect(malice, ids, meta_settings, code="mock-code-two", outcome="choose_account")
    body = status(malice, ids)
    assert body["status"] == "needs_account_choice" and len(body["candidates"]) == 2
    assert body["username"] is None
    response = malice.post(base(ids) + "/sync")
    assert response.status_code == 409 and response.json()["error"]["code"] == "instagram_not_connected"
    for bad in ("17840000000000099", "not-digits", ""):
        assert malice.post(base(ids) + "/select-account", json={"ig_user_id": bad}).status_code == 422
    chosen = malice.post(base(ids) + "/select-account", json={"ig_user_id": "17840000000000002"})
    assert chosen.status_code == 200 and chosen.json()["username"] == "cafe.lumen.eventos"
    assert chosen.json()["status"] == "connected" and chosen.json()["candidates"] == []
    again = malice.post(base(ids) + "/select-account", json={"ig_user_id": "17840000000000002"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "no_account_choice_pending"


# --- sync ---------------------------------------------------------------------------------------


def test_a_sync_stores_profile_and_media_and_leaks_nothing(malice, ids, meta_settings, owner_engine,
                                                           worker_engine):
    connect(malice, ids, meta_settings)
    job_id = start_sync(malice, ids)
    again = malice.post(base(ids) + "/sync")
    assert again.status_code == 200 and again.json()["already_running"] is True
    assert again.json()["job_id"] == job_id
    run_worker(meta_settings, worker_engine)
    done = job(malice, ids, job_id)
    assert done["status"] == "succeeded" and done["kind"] == "instagram_sync"
    connection_id = scalar(owner_engine, "SELECT id FROM instagram_connections")
    assert done["input"] == {"connection_id": str(connection_id)}

    body = status(malice, ids)
    assert body["profile"]["followers_count"] == 1840 and body["last_synced_at"] is not None
    assert body["last_sync_job_id"] == job_id and body["last_error"] is None
    items = malice.get(base(ids) + "/media").json()["items"]
    assert len(items) == 3
    by_id = {i["ig_media_id"]: i for i in items}
    third = by_id["18000000000000003"]
    assert third["metrics"]["like_count"] is None and third["unavailable"]["like_count"] == "not_returned_by_api"
    assert "views" in by_id["18000000000000002"]["unavailable"]
    assert by_id["18000000000000001"]["metrics"]["views"] == 7300 and all(i["source"] == "mock" for i in items)

    response = malice.get(f"/api/v1/orgs/{ids['org_a']}/jobs/{job_id}/result")
    result = response.json()
    assert result["schema_version"] == "instagram_sync.v1"
    assert result["result"]["synthetic"] is True and result["result"]["read_only"] is True
    assert "mock-token" not in response.text
    assert scalar(owner_engine, "SELECT count(*) FROM usage_events WHERE job_id = :j", j=job_id) >= 1
    assert "mock-token" not in repr(rows(owner_engine, "SELECT input, error FROM jobs"))
    assert len(audit(owner_engine, "instagram.synced")) == 1
    assert "mock-token" not in "".join(a["data"] for a in audit(owner_engine))

    # A second sync upserts: the same media is refreshed, not added again
    # (before 0016 it deleted and re-inserted; history must survive a sync).
    first_ids = {r["id"] for r in rows(owner_engine, "SELECT id FROM instagram_media")}
    synced(malice, ids, meta_settings, worker_engine)
    assert count(owner_engine, "instagram_media") == 3
    assert {r["id"] for r in rows(owner_engine, "SELECT id FROM instagram_media")} == first_ids


def test_without_the_insights_permission_every_insight_says_why(malice, ids, meta_settings, worker_engine):
    connect(malice, ids, meta_settings, code="mock-code-basic")
    assert status(malice, ids)["insights_permission"] is False
    job_id = synced(malice, ids, meta_settings, worker_engine)
    items = malice.get(base(ids) + "/media").json()["items"]
    for item in items:
        assert item["metrics"]["comments_count"] is not None
        for name, reason in item["unavailable"].items():
            if name not in ("like_count", "comments_count"):
                assert reason == "permission_not_granted"
        assert item["metrics"].get("reach") is None
    result = malice.get(f"/api/v1/orgs/{ids['org_a']}/jobs/{job_id}/result").json()["result"]
    assert result["insights_permission"] is False


def test_revoked_access_deletes_the_token_and_asks_to_authorize_again(
        malice, ids, meta_settings, owner_engine, worker_engine):
    connect(malice, ids, meta_settings, code="mock-code-revoked")
    job_id = start_sync(malice, ids)
    run_worker(meta_settings, worker_engine)
    failed = job(malice, ids, job_id)
    assert failed["status"] == "failed" and failed["error"]["code"] == "meta_token_invalid"
    assert failed["attempt"] == 1
    body = status(malice, ids)
    assert body["status"] == "reauthorization_required" and body["last_error"] == "meta_token_invalid"
    assert scalar(owner_engine, "SELECT token_ciphertext FROM instagram_connections") is None
    assert len(audit(owner_engine, "instagram.reauthorization_required")) == 1
    response = malice.post(base(ids) + "/sync")
    assert response.status_code == 409 and response.json()["error"]["code"] == "instagram_not_connected"
    connect(malice, ids, meta_settings)
    body = status(malice, ids)
    assert body["status"] == "connected" and body["last_error"] is None
    assert scalar(owner_engine, "SELECT token_ciphertext IS NOT NULL FROM instagram_connections") is True


def test_disconnect_removes_the_token_and_everything_read(malice, ids, meta_settings, owner_engine,
                                                          worker_engine):
    connect(malice, ids, meta_settings)
    synced(malice, ids, meta_settings, worker_engine)
    assert count(owner_engine, "instagram_media") == 3
    response = malice.post(base(ids) + "/disconnect")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "disconnected" and body["profile"] is None and body["disconnected_at"]
    assert scalar(owner_engine, "SELECT token_ciphertext FROM instagram_connections") is None
    assert count(owner_engine, "instagram_media") == 0
    (entry,) = audit(owner_engine, "instagram.disconnected")
    assert '"media_deleted": 3' in entry["data"] or '"media_deleted":3' in entry["data"]
    assert malice.get(base(ids) + "/media").json()["items"] == []
    again = malice.post(base(ids) + "/disconnect")
    assert again.status_code == 409 and again.json()["error"]["code"] == "instagram_not_connected"
    assert malice.post(base(ids) + "/sync").status_code == 409


def test_a_sync_that_finishes_after_a_disconnect_stores_nothing(malice, ids, meta_settings, owner_engine,
                                                                worker_engine):
    connect(malice, ids, meta_settings)
    job_id = start_sync(malice, ids)
    assert malice.post(base(ids) + "/disconnect").status_code == 200
    run_worker(meta_settings, worker_engine)
    failed = job(malice, ids, job_id)
    assert failed["status"] == "failed" and failed["error"]["code"] == "instagram_not_connected"
    assert count(owner_engine, "instagram_media") == 0
    assert status(malice, ids)["status"] == "disconnected"


def test_a_result_arriving_after_a_disconnect_is_refused_by_the_store(
        malice, ids, meta_settings, owner_engine, worker_engine):
    connect(malice, ids, meta_settings)
    job_id = start_sync(malice, ids)
    result = instagram_sync.run_sync(
        meta=MockMeta(dialog_url="", redirect_uri=""), token="mock-token-ok",
        ig_user_id="17840000000000001", scopes=["instagram_basic", "instagram_manage_insights"])
    assert malice.post(base(ids) + "/disconnect").status_code == 200
    with pytest.raises(LookupError):
        with tenant_tx(worker_engine, org_id=ids["org_a"]) as conn:
            store.apply_sync(conn, org_id=ids["org_a"], job_id=uuid.UUID(job_id), result=result)
    assert count(owner_engine, "instagram_media") == 0


def test_a_connection_of_another_mode_is_not_read(malice, alice, ids, meta_settings, settings, owner_engine,
                                                  worker_engine):
    connect(malice, ids, meta_settings)
    job_id = start_sync(malice, ids)
    response = alice.post(base(ids) + "/sync")  # plain app: meta_mode is None
    assert response.status_code == 409 and response.json()["error"]["code"] == "meta_not_configured"
    run_worker(settings, worker_engine)  # the worker's settings say no mode either
    failed = job(malice, ids, job_id)
    assert failed["status"] == "failed" and failed["error"]["code"] == "meta_mode_mismatch"
    assert count(owner_engine, "instagram_media") == 0


def test_a_live_connection_on_a_mock_installation_is_refused(malice, ids, meta_settings, owner_engine):
    connect(malice, ids, meta_settings)
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE instagram_connections SET source = 'live'"))
    response = malice.post(base(ids) + "/sync")
    assert response.status_code == 409 and response.json()["error"]["code"] == "meta_mode_mismatch"


# --- database role, job endpoint, mock page ---------------------------------------------------------


def test_the_api_role_cannot_read_the_token_column(malice, ids, meta_settings, app_engine):
    connect(malice, ids, meta_settings)
    with pytest.raises(ProgrammingError, match="permission denied"):
        with tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
            conn.execute(text("SELECT token_ciphertext FROM instagram_connections"))
    with pytest.raises(ProgrammingError, match="permission denied"):
        with tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
            conn.execute(text("SELECT * FROM instagram_connections"))
    with tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
        assert conn.execute(text("SELECT status FROM instagram_connections")).scalars().all() == ["connected"]


def test_the_job_endpoint_does_not_accept_the_kind(malice, ids, owner_engine):
    response = malice.post(f"/api/v1/orgs/{ids['org_a']}/jobs",
                           json={"kind": "instagram_sync", "brand_id": str(ids["brand_a"])},
                           headers={"Idempotency-Key": uuid.uuid4().hex})
    assert response.status_code == 422
    assert count(owner_engine, "jobs") == 0


def test_the_mock_dialog_says_what_it_is_and_escapes_the_state(malice):
    response = malice.get("/api/v1/meta/mock/dialog", params={"state": "abc"})
    assert response.status_code == 200 and "text/html" in response.headers["content-type"]
    assert "This is not Meta" in response.text
    for element_id in ("mock-allow-ok", "mock-allow-basic", "mock-allow-two", "mock-allow-none",
                       "mock-allow-revoked", "mock-deny"):
        assert f'id="{element_id}"' in response.text
    assert "state=abc" in response.text and "error=access_denied" in response.text
    hostile = malice.get("/api/v1/meta/mock/dialog", params={"state": '"><script>alert(1)</script>'})
    assert hostile.status_code == 200
    assert "<script>" not in hostile.text and '"><' not in hostile.text.replace('">' + "<", "")
