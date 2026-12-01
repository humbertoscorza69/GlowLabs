"""Self-service password change (F1-03): needs the current password, ends
every session of the user, is rate limited, and leaves no password anywhere
but its Argon2id hash."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from account_helpers import NEW_PASSWORD, audit_actions, error_code
from conftest import TEST_PASSWORD, ApiClient
from glowlabs.db.engine import tenant_tx
from glowlabs.security import hash_password

URL = "/api/v1/auth/password"


def _change(client, current=TEST_PASSWORD, new=NEW_PASSWORD):
    return client.post(URL, json={"current_password": current, "new_password": new})


def _stored(owner_engine, email="owner@aurora.test"):
    with owner_engine.connect() as conn:
        return tuple(conn.execute(
            text("SELECT password_hash, password_changed_at FROM users WHERE email = :e"), {"e": email}).one())


def test_wrong_current_password_changes_nothing(alice, owner_engine):
    before = _stored(owner_engine)
    response = _change(alice, current="not-the-current-password")
    assert (response.status_code, error_code(response)) == (403, "current_password_incorrect")
    assert response.json()["error"]["details"] == [{"field": "current_password", "code": "incorrect"}]
    assert _stored(owner_engine) == before and before[1] is None
    assert alice.get("/api/v1/auth/me").status_code == 200  # still signed in


def test_successful_change_ends_every_session_and_requires_a_new_login(app, bob, owner_engine, ids, caplog):
    caplog.set_level("DEBUG")
    first = ApiClient(app, "owner@aurora.test")
    second = ApiClient(app, "owner@aurora.test")
    old_hash = _stored(owner_engine)[0]

    response = _change(first)
    assert response.status_code == 200
    assert response.json() == {"ok": True, "revoked_sessions": 2}
    assert NEW_PASSWORD not in response.text and TEST_PASSWORD not in response.text
    assert 'glowlabs_session=""' in response.headers["set-cookie"]

    # Both sessions are dead, whatever cookie they still hold.
    for client in (first, second):
        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.get(f"/api/v1/orgs/{ids['org_a']}/brands").status_code == 401
    # The old password is gone, the new one works.
    assert ApiClient(app).login("owner@aurora.test", TEST_PASSWORD).status_code == 401
    assert ApiClient(app).login("owner@aurora.test", NEW_PASSWORD).status_code == 200
    new_hash, changed_at = _stored(owner_engine)
    assert new_hash != old_hash and new_hash.startswith("$argon2id$") and changed_at is not None
    # Nobody else is affected.
    assert bob.get("/api/v1/auth/me").status_code == 200
    assert _stored(owner_engine, "owner@boreal.test")[1] is None

    assert audit_actions(owner_engine, ids["org_a"], "user.") == ["user.password_changed"]
    assert audit_actions(owner_engine, ids["org_b"], "user.") == []
    with owner_engine.connect() as conn:
        everything = " ".join(conn.execute(text("SELECT t::text FROM audit_events t")).scalars())
    for secret in (NEW_PASSWORD, TEST_PASSWORD, new_hash, old_hash):
        assert secret not in everything and secret not in caplog.text


def test_new_password_is_validated(alice, owner_engine):
    before = _stored(owner_engine)
    short = _change(alice, new="too-short")
    assert short.status_code == 422
    assert short.json()["error"]["details"] == [{"field": "new_password", "code": "string_too_short"}]
    same = _change(alice, new=TEST_PASSWORD)
    assert same.status_code == 422
    assert same.json()["error"]["details"] == [{"field": "new_password", "code": "same_as_current"}]
    extra = alice.post(URL, json={"current_password": TEST_PASSWORD, "new_password": NEW_PASSWORD,
                                  "user_id": "00000000-0000-0000-0000-000000000000"})
    assert extra.status_code == 422
    assert _stored(owner_engine) == before
    # Validation messages never echo what was typed.
    assert "too-short" not in short.text and TEST_PASSWORD not in same.text


def test_needs_a_session_and_the_csrf_token(app, alice, owner_engine):
    before = _stored(owner_engine)
    anonymous = _change(ApiClient(app))
    assert (anonymous.status_code, error_code(anonymous)) == (401, "unauthenticated")
    del alice.http.headers["X-CSRF-Token"]
    assert error_code(_change(alice)) == "csrf_failed"
    foreign = alice.http.post(
        URL, json={"current_password": TEST_PASSWORD, "new_password": NEW_PASSWORD},
        headers={"Origin": "https://evil.example", "X-CSRF-Token": alice.me["csrf_token"]})
    assert error_code(foreign) == "origin_not_allowed"
    assert _stored(owner_engine) == before


def test_repeated_wrong_attempts_are_limited_per_user(alice, bob, owner_engine):
    before = _stored(owner_engine)
    for _ in range(5):
        assert _change(alice, current="wrong-guess").status_code == 403
    blocked = _change(alice)  # even the right password is refused for a while
    assert (blocked.status_code, error_code(blocked)) == (429, "too_many_attempts")
    assert _stored(owner_engine) == before
    assert _change(bob).status_code == 200  # other users are not affected


def test_database_applies_the_change_only_against_the_verified_hash(app_engine, owner_engine, ids):
    user = ids["users"]["owner@aurora.test"]
    current = _stored(owner_engine)[0]
    with pytest.raises(DBAPIError) as refused, tenant_tx(app_engine, user_id=user) as conn:
        conn.execute(text("SELECT auth_change_own_password(:old, :new)"),
                     {"old": hash_password("something else"), "new": hash_password(NEW_PASSWORD)})
    assert refused.value.orig.diag.message_primary == "password_changed_concurrently"
    # Not a hash, or nobody signed in: refused.
    for user_id, new in ((user, "plain text"), (None, hash_password(NEW_PASSWORD))):
        with pytest.raises(DBAPIError) as refused, tenant_tx(app_engine, user_id=user_id) as conn:
            conn.execute(text("SELECT auth_change_own_password(:old, :new)"), {"old": current, "new": new})
        assert refused.value.orig.diag.message_primary == "forbidden"
    assert _stored(owner_engine)[0] == current
    # It only ever changes the caller: there is no user parameter at all.
    with tenant_tx(app_engine, user_id=user) as conn:
        assert conn.execute(text("SELECT auth_change_own_password(:old, :new)"),
                            {"old": current, "new": hash_password(NEW_PASSWORD)}).scalar() == 0
    assert _stored(owner_engine, "owner@boreal.test")[1] is None
