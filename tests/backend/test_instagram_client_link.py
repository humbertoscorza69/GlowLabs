"""Client connection links: an agency member creates a link, the client (no
GlowLabs account, no session, its own browser) authorizes the brand's
Instagram account through the built-in Meta mock. Nothing leaves the machine."""

import hashlib
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from sqlalchemy import text

from conftest import ApiClient, scalar
from test_instagram_connection_api import (
    audit, base, callback, connect, count, rows, run_worker, start, start_sync, status,
)

LINK = "/api/v1/meta/client-link"


def create_link(client, ids, expect=201, **body):
    response = client.post(base(ids) + "/invitations", json=body)
    assert response.status_code == expect, response.text
    data = response.json()
    return (data["url"].split("#", 1)[1] if expect == 201 else None), data


def browser(meta_app) -> TestClient:
    """The client's own browser: no session, its own cookie jar."""
    return TestClient(meta_app)


def start_link(client, token, expect=200):
    response = client.post(LINK + "/start", json={"token": token})
    assert response.status_code == expect, response.text
    if expect != 200:
        return response.json()["error"]["code"]
    return parse_qs(urlsplit(response.json()["authorization_url"]).query)["state"][0]


def outcome(response, settings):
    assert response.status_code == 303, response.text
    prefix = f"{settings.web_base_url}/connect/result?outcome="
    assert response.headers["location"].startswith(prefix), response.headers["location"]
    return response.headers["location"].removeprefix(prefix)


def client_connect(meta_app, token, settings, code="mock-code-ok"):
    b = browser(meta_app)
    state = start_link(b, token)
    return b, state, outcome(callback(b, state, code=code), settings)


def links(client, ids, **kw):
    response = client.get(base(ids, **kw) + "/invitations")
    assert response.status_code == 200, response.text
    return response.json()["items"]


def result(client):
    response = client.get(LINK + "/result")
    assert response.status_code == 200, response.text
    return response.json()


# --- success ------------------------------------------------------------------------------


def test_a_client_connects_from_its_own_browser(malice, meta_app, ids, meta_settings, owner_engine):
    token, created = create_link(malice, ids)
    assert created["status"] == "pending" and created["url"].startswith(f"{meta_settings.web_base_url}/connect#")
    (row,) = rows(owner_engine, "SELECT token_digest, created_by FROM instagram_invitations")
    assert row["token_digest"] == hashlib.sha256(token.encode()).hexdigest()
    assert token not in repr(rows(owner_engine, "SELECT * FROM instagram_invitations"))

    client = browser(meta_app)
    info = client.post(LINK + "/inspect", json={"token": token}).json()
    assert info == {"status": "pending", "organization_name": info["organization_name"],
                    "brand_name": info["brand_name"], "expires_at": info["expires_at"], "mode": "mock",
                    "read_only": True, "permissions": ["instagram_basic", "instagram_manage_insights"]}
    assert info["organization_name"] and info["brand_name"]
    assert scalar(owner_engine, "SELECT opened_at IS NOT NULL FROM instagram_invitations") is True
    assert result(client) == {"outcome": "none"}

    response = client.post(LINK + "/start", json={"token": token})
    cookie = response.headers["set-cookie"]
    assert "glowlabs_connect=" in cookie and "HttpOnly" in cookie and "Path=/api/v1/meta" in cookie
    assert "samesite=lax" in cookie.lower() and "Max-Age=3600" in cookie
    state = parse_qs(urlsplit(response.json()["authorization_url"]).query)["state"][0]
    assert result(client)["outcome"] == "pending"
    assert outcome(callback(client, state, code="mock-code-ok"), meta_settings) == "connected"

    body = status(malice, ids)
    assert body["status"] == "connected" and body["connected_via_invitation"] is True
    assert body["username"] == "cafe.lumen.demo"
    assert scalar(owner_engine, "SELECT connected_by FROM instagram_connections") is None
    done = result(client)
    assert (done["outcome"], done["username"], done["connection_status"], done["can_retry"]) == (
        "connected", "cafe.lumen.demo", "connected", False)
    (item,) = links(malice, ids)
    assert (item["status"], item["last_outcome"]) == ("used", "connected") and item["used_at"]
    assert scalar(owner_engine, "SELECT connection_id FROM instagram_invitations") == \
        scalar(owner_engine, "SELECT id FROM instagram_connections")
    # Another browser learns nothing from the result page.
    assert result(browser(meta_app)) == {"outcome": "none"}
    stranger = browser(meta_app)
    stranger.cookies.set("glowlabs_connect", "x" * 43, path="/api/v1/meta")
    assert result(stranger) == {"outcome": "none"}

    actions = [a["action"] for a in audit(owner_engine)]
    assert actions == ["instagram.invitation_created", "instagram.client_authorization_started",
                       "instagram.connected"]
    everything = repr(rows(owner_engine, "SELECT * FROM audit_events")) + repr(
        rows(owner_engine, "SELECT * FROM instagram_invitation_states"))
    for secret in (token, row["token_digest"], state, "mock-code-ok", "mock-token"):
        assert secret not in everything
    for response in (client.get(LINK + "/result"), malice.get(base(ids) + "/invitations"), malice.get(base(ids))):
        for secret in (token, row["token_digest"], state):
            assert secret not in response.text


def test_a_browser_with_a_member_session_still_takes_the_client_path(malice, ids, meta_settings, owner_engine):
    token, _ = create_link(malice, ids)
    state = start_link(malice.http, token)
    assert outcome(callback(malice, state, code="mock-code-ok"), meta_settings) == "connected"
    assert scalar(owner_engine, "SELECT connected_by FROM instagram_connections") is None
    assert scalar(owner_engine, "SELECT count(*) FROM meta_oauth_states") == 0
    (entry,) = audit(owner_engine, "instagram.connected")
    assert "client-link" in repr(rows(owner_engine, "SELECT actor_label FROM audit_events"
                                      " WHERE action = 'instagram.connected'"))
    assert entry["organization_id"] == ids["org_a"]


def test_two_accounts_need_the_agency_to_choose(malice, meta_app, ids, meta_settings):
    token, _ = create_link(malice, ids)
    client, _state, word = client_connect(meta_app, token, meta_settings, code="mock-code-two")
    assert word == "choose_account"
    shown = result(client)
    assert shown["accounts"] == ["cafe.lumen.demo", "cafe.lumen.eventos"]
    assert shown["connection_status"] == "needs_account_choice"
    chosen = malice.post(base(ids) + "/select-account", json={"ig_user_id": "17840000000000002"})
    assert chosen.status_code == 200 and chosen.json()["username"] == "cafe.lumen.eventos"
    assert result(client)["username"] == "cafe.lumen.eventos"


# --- the link stays usable after a denial, and only then ------------------------------------


def test_a_denial_keeps_the_link_usable(malice, meta_app, ids, meta_settings, owner_engine):
    token, _ = create_link(malice, ids)
    client = browser(meta_app)
    state = start_link(client, token)
    assert outcome(callback(client, state, error="access_denied"), meta_settings) == "denied"
    assert result(client)["outcome"] == "denied" and result(client)["can_retry"] is True
    assert links(malice, ids)[0]["status"] == "pending" and count(owner_engine, "instagram_connections") == 0
    cookie = client.cookies.get("glowlabs_connect")
    again = start_link(client, token)
    assert client.cookies.get("glowlabs_connect") == cookie  # the same browser keeps its cookie
    assert outcome(callback(client, again, code="mock-code-ok"), meta_settings) == "connected"
    assert start_link(browser(meta_app), token, expect=409) == "invitation_used"
    assert browser(meta_app).post(LINK + "/inspect", json={"token": token}).json()["status"] == "used"


def test_a_replayed_state_changes_nothing(malice, meta_app, ids, meta_settings, owner_engine):
    token, _ = create_link(malice, ids)
    client, state, word = client_connect(meta_app, token, meta_settings)
    assert word == "connected"
    before = rows(owner_engine, "SELECT * FROM instagram_connections") + rows(
        owner_engine, "SELECT * FROM instagram_invitations") + rows(
        owner_engine, "SELECT * FROM instagram_invitation_states")
    assert outcome(callback(client, state, code="mock-code-ok"), meta_settings) == "invalid_state"
    assert outcome(callback(client, state, code="mock-code-two"), meta_settings) == "invalid_state"
    after = rows(owner_engine, "SELECT * FROM instagram_connections") + rows(
        owner_engine, "SELECT * FROM instagram_invitations") + rows(
        owner_engine, "SELECT * FROM instagram_invitation_states")
    assert after == before and len(audit(owner_engine, "instagram.connected")) == 1


def test_a_state_from_another_browser_is_refused_and_not_used_up(
        malice, meta_app, ids, meta_settings, owner_engine):
    token, _ = create_link(malice, ids)
    legit = browser(meta_app)
    state = start_link(legit, token)
    before = rows(owner_engine, "SELECT * FROM instagram_invitation_states") + rows(
        owner_engine, "SELECT * FROM instagram_invitations")
    assert outcome(callback(browser(meta_app), state, code="mock-code-ok"), meta_settings) == "invalid_state"
    other = browser(meta_app)
    other.post(LINK + "/start", json={"token": token})  # its own, different cookie
    assert outcome(callback(other, state, code="mock-code-two"), meta_settings) == "invalid_state"
    # A third party holding the state's address changed nothing and used up nothing.
    assert rows(owner_engine, "SELECT * FROM instagram_invitation_states WHERE id IN"
                " (SELECT id FROM instagram_invitation_states ORDER BY created_at LIMIT 1)") == before[:1]
    assert count(owner_engine, "instagram_connections") == 0
    assert links(malice, ids)[0]["status"] == "pending"
    assert len(audit(owner_engine, "instagram.client_authorization_rejected")) == 2
    assert "wrong_browser" in audit(owner_engine, "instagram.client_authorization_rejected")[0]["data"]
    # The browser that started it still completes it.
    assert outcome(callback(legit, state, code="mock-code-ok"), meta_settings) == "connected"


def test_expired_link_and_expired_state(malice, meta_app, ids, meta_settings, owner_engine):
    token, _ = create_link(malice, ids)
    client = browser(meta_app)
    state = start_link(client, token)
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE instagram_invitation_states SET created_at = now() - interval '30 minutes',"
                          " expires_at = now() - interval '20 minutes'"))
    assert outcome(callback(client, state, code="mock-code-ok"), meta_settings) == "expired_state"
    assert count(owner_engine, "instagram_connections") == 0
    state = start_link(client, token)
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE instagram_invitations SET created_at = now() - interval '4 days',"
                          " expires_at = now() - interval '1 hour'"))
    assert client.post(LINK + "/inspect", json={"token": token}).json()["status"] == "expired"
    assert start_link(client, token, expect=409) == "invitation_expired"
    assert outcome(callback(client, state, code="mock-code-ok"), meta_settings) == "link_expired"
    assert links(malice, ids)[0]["status"] == "expired"
    assert count(owner_engine, "instagram_connections") == 0


def test_a_revoked_link_refuses_everything(malice, meta_app, ids, meta_settings, owner_engine):
    token, created = create_link(malice, ids)
    client = browser(meta_app)
    state = start_link(client, token)
    revoked = malice.post(base(ids) + f"/invitations/{created['id']}/revoke")
    assert revoked.status_code == 200 and revoked.json()["status"] == "revoked"
    again = malice.post(base(ids) + f"/invitations/{created['id']}/revoke")
    assert again.status_code == 409 and again.json()["error"]["code"] == "invitation_not_pending"
    assert client.post(LINK + "/inspect", json={"token": token}).json()["status"] == "revoked"
    assert start_link(client, token, expect=409) == "invitation_revoked"
    assert outcome(callback(client, state, code="mock-code-ok"), meta_settings) == "invalid_state"
    assert result(client)["outcome"] == "link_revoked" and result(client)["can_retry"] is False
    assert count(owner_engine, "instagram_connections") == 0
    assert len(audit(owner_engine, "instagram.invitation_revoked")) == 1


def test_unknown_tokens_learn_nothing_and_origins_are_checked(meta_app, malice, ids):
    client = browser(meta_app)
    assert client.post(LINK + "/inspect", json={"token": "z" * 43}).json() == {"status": "invalid"}
    assert client.post(LINK + "/inspect", json={"token": "short"}).status_code == 422
    assert client.post(LINK + "/start", json={"token": "z" * 43}).json()["error"]["code"] == "invitation_not_found"
    token, _ = create_link(malice, ids)
    evil = {"Origin": "https://evil.example"}
    for path in ("/inspect", "/start"):
        response = client.post(LINK + path, json={"token": token}, headers=evil)
        assert response.status_code == 403 and response.json()["error"]["code"] == "origin_not_allowed"


# --- agency side: limits, roles, tenants ---------------------------------------------------------


def test_limits_and_configuration(malice, alice, ids):
    for _ in range(5):
        create_link(malice, ids, expires_in_hours=1)
    _, error = create_link(malice, ids, expect=409)
    assert error["error"]["code"] == "too_many_invitations"
    assert malice.post(base(ids) + "/invitations", json={"expires_in_hours": 169}).status_code == 422
    assert malice.post(base(ids) + "/invitations", json={"expires_in_hours": 0}).status_code == 422
    assert len(links(malice, ids)) == 5
    response = alice.post(base(ids) + "/invitations", json={})  # app without Meta configured
    assert response.status_code == 409 and response.json()["error"]["code"] == "meta_not_configured"


def test_roles(malice, meta_app, ids):
    _, created = create_link(malice, ids)
    editor, viewer = ApiClient(meta_app, "editor@aurora.test"), ApiClient(meta_app, "viewer@aurora.test")
    for member in (editor, viewer):
        assert member.post(base(ids) + "/invitations", json={}).status_code == 403
        assert member.post(base(ids) + f"/invitations/{created['id']}/revoke").status_code == 403
    assert len(links(viewer, ids)) == 1


def test_tenants_are_isolated(malice, mbob, meta_app, ids, meta_settings, owner_engine):
    token, created = create_link(malice, ids)
    assert mbob.get(base(ids, org="org_b") + "/invitations").status_code == 404
    assert mbob.post(base(ids, org="org_b") + f"/invitations/{created['id']}/revoke").status_code == 404
    revoke_b = mbob.post(base(ids, org="org_b", brand="brand_b") + f"/invitations/{created['id']}/revoke")
    assert revoke_b.status_code == 404 and revoke_b.json()["error"]["code"] == "invitation_not_found"
    assert links(mbob, ids, org="org_b", brand="brand_b") == []
    assert client_connect(meta_app, token, meta_settings)[2] == "connected"
    for table in ("instagram_connections", "instagram_invitations", "instagram_invitation_states"):
        assert {r["organization_id"] for r in rows(owner_engine, f"SELECT organization_id FROM {table}")} \
            == {ids["org_a"]}
    assert status(mbob, ids, org="org_b", brand="brand_b")["status"] == "not_connected"


def test_member_and_client_states_do_not_cross(malice, meta_app, ids, meta_settings, owner_engine):
    member_state = start(malice, ids)
    response = callback(browser(meta_app), member_state, code="mock-code-ok")
    assert response.headers["location"] == f"{meta_settings.web_base_url}/login"
    assert scalar(owner_engine, "SELECT consumed_at IS NULL FROM meta_oauth_states") is True
    token, _ = create_link(malice, ids)
    client_state = start_link(browser(meta_app), token)
    # Taken by the client path (wrong browser), never by the member path.
    assert outcome(callback(malice, client_state, code="mock-code-ok"), meta_settings) == "invalid_state"
    assert count(owner_engine, "instagram_connections") == 0


def test_media_survives_only_a_reauthorization_of_the_same_account(
        malice, meta_app, ids, meta_settings, owner_engine, worker_engine):
    connect(malice, ids, meta_settings)
    start_sync(malice, ids)
    run_worker(meta_settings, worker_engine)
    assert count(owner_engine, "instagram_media") == 3
    token, _ = create_link(malice, ids)
    assert client_connect(meta_app, token, meta_settings)[2] == "connected"
    assert count(owner_engine, "instagram_media") == 3  # same account: kept
    token, _ = create_link(malice, ids)
    # Another account through a link waits for the agency; nothing changes yet.
    assert client_connect(meta_app, token, meta_settings, code="mock-code-history")[2] == "awaiting_approval"
    assert count(owner_engine, "instagram_media") == 3
    pending = status(malice, ids)["pending_replacement"]
    approved = malice.post(base(ids) + f"/pending-replacement/{pending['id']}/approve")
    assert approved.status_code == 200, approved.text
    assert count(owner_engine, "instagram_media") == 0  # another account: never mixed
    assert status(malice, ids)["username"] == "cafe.lumen.archive"


def test_disconnect_revokes_pending_links(malice, meta_app, ids, meta_settings, owner_engine):
    connect(malice, ids, meta_settings)
    token, _ = create_link(malice, ids)
    state = start_link(browser(meta_app), token)
    assert malice.post(base(ids) + "/disconnect").status_code == 200
    assert links(malice, ids)[0]["status"] == "revoked"
    assert scalar(owner_engine, "SELECT outcome FROM instagram_invitation_states") == "link_revoked"
    assert state


def test_the_mock_dialog_lists_every_scenario(malice):
    from glowlabs.integrations.meta.mock import SCENARIOS

    page = malice.get("/api/v1/meta/mock/dialog", params={"state": "abc"}).text
    for name in SCENARIOS:
        assert f'id="mock-allow-{name}"' in page and f"code=mock-code-{name}" in page
    assert 'id="mock-deny"' in page
