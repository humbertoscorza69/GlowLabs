"""Login, revocable sessions, CSRF and origin checks."""

from sqlalchemy import text

from conftest import TEST_PASSWORD, ApiClient


def test_login_returns_identity_and_memberships(alice, ids):
    me = alice.get("/api/v1/auth/me").json()
    assert me["user"]["email"] == "owner@aurora.test"
    assert "password_hash" not in me["user"]
    assert [m["organization_id"] for m in me["memberships"]] == [str(ids["org_a"])]
    assert me["memberships"][0]["role"] == "owner"
    assert "job:submit" in me["memberships"][0]["permissions"]


def test_session_cookie_is_httponly_and_token_is_not_stored_in_clear(app, owner_engine):
    client = ApiClient(app)
    response = client.login("owner@aurora.test")
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    token = client.http.cookies["glowlabs_session"]
    with owner_engine.connect() as conn:
        stored = conn.execute(text("SELECT token_hash FROM sessions")).scalars().all()
    assert token not in stored and len(stored) == 1


def test_wrong_password_and_unknown_user_get_the_same_answer(app):
    client = ApiClient(app)
    wrong = client.login("owner@aurora.test", "wrong-password")
    unknown = client.login("nobody@aurora.test", TEST_PASSWORD)
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["code"] == unknown.json()["error"]["code"] == "invalid_credentials"


def test_requests_without_session_are_rejected(app, ids):
    client = ApiClient(app)
    for path in ("/api/v1/auth/me", f"/api/v1/orgs/{ids['org_a']}/brands",
                 f"/api/v1/orgs/{ids['org_a']}/jobs", f"/api/v1/orgs/{ids['org_a']}/usage-events"):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.json()["error"]["code"] == "unauthenticated"


def test_logout_revokes_the_session_server_side(app, ids):
    client = ApiClient(app, "owner@aurora.test")
    token = client.http.cookies["glowlabs_session"]
    assert client.post("/api/v1/auth/logout").status_code == 200

    # Replaying the old cookie must fail: revocation is not just cookie deletion.
    replay = ApiClient(app)
    replay.http.cookies.set("glowlabs_session", token)
    assert replay.get("/api/v1/auth/me").status_code == 401
    assert replay.get(f"/api/v1/orgs/{ids['org_a']}/brands").status_code == 401


def test_logout_all_revokes_other_sessions(app):
    first = ApiClient(app, "owner@aurora.test")
    second = ApiClient(app, "owner@aurora.test")
    assert second.post("/api/v1/auth/logout-all").json()["revoked_sessions"] == 2
    assert first.get("/api/v1/auth/me").status_code == 401


def test_expired_session_is_rejected(alice, owner_engine):
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE sessions SET expires_at = now() - interval '1 second'"))
    assert alice.get("/api/v1/auth/me").status_code == 401


def test_deactivated_user_loses_access(alice, owner_engine):
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_active = false WHERE email = 'owner@aurora.test'"))
    assert alice.get("/api/v1/auth/me").status_code == 401


def test_state_changing_request_requires_csrf_token(alice, ids):
    del alice.http.headers["X-CSRF-Token"]
    response = alice.post(
        f"/api/v1/orgs/{ids['org_a']}/brands", json={"name": "No CSRF", "slug": "no-csrf"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


def test_foreign_origin_is_rejected(alice, app, ids):
    response = alice.post(
        f"/api/v1/orgs/{ids['org_a']}/brands",
        json={"name": "Evil", "slug": "evil"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "origin_not_allowed"
    login = ApiClient(app).http.post(
        "/api/v1/auth/login",
        json={"email": "owner@aurora.test", "password": TEST_PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert login.status_code == 403


def test_repeated_failed_logins_are_throttled(app):
    client = ApiClient(app)
    for _ in range(5):
        assert client.login("owner@aurora.test", "wrong").status_code == 401
    blocked = client.login("owner@aurora.test", TEST_PASSWORD)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "too_many_attempts"
    # Other accounts are unaffected.
    assert client.login("owner@boreal.test").status_code == 200
