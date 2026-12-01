"""Review findings ACC-R1 and ACC-R2 (migration 0011).

ACC-R1: a login and a password change of the same user are serialized by the
database, in both orders. ACC-R2: replacing an open invitation needs the
authority to revoke it. Concurrency tests hold the first transaction open
and wait until the second one is really blocked, so they do not depend on
timing. Synthetic accounts only."""

import threading

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from account_helpers import (
    NEW_PASSWORD, add_user, audit_actions, error_code, invitations_url, invite,
)
from conftest import TEST_PASSWORD, ApiClient, wait_for
from glowlabs.api import routes_auth
from glowlabs.db.engine import make_engine, tenant_tx
from glowlabs.db.migrate import downgrade, upgrade
from glowlabs.db.provision import provision
from glowlabs.security import hash_password, token_digest
from glowlabs.seed import seed
from test_migrations import HEAD

ISSUE = text("SELECT auth_issue_session(:u, :verified, :h, 'csrf', 12)")
CHANGE = text("SELECT auth_change_own_password(:old, :new)")
LOOKUP = "/api/v1/invitations/lookup"


def _waiting(owner_engine) -> int:
    with owner_engine.connect() as conn:
        return conn.execute(text("SELECT count(*) FROM pg_locks WHERE NOT granted")).scalar()


def _hash(owner_engine, email="owner@aurora.test") -> str:
    with owner_engine.connect() as conn:
        return conn.execute(text("SELECT password_hash FROM users WHERE email = :e"), {"e": email}).scalar()


def _sessions(owner_engine, user) -> list[tuple]:
    with owner_engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text(
            "SELECT token_hash, revoked_at IS NOT NULL FROM sessions WHERE user_id = :u ORDER BY created_at, id"),
            {"u": user})]


def _refusal(exc) -> str:
    return exc.orig.diag.message_primary


# --- ACC-R1, at the database boundary ----------------------------------------


def test_password_change_first_then_old_credential_issues_no_session(app_engine, owner_engine, ids):
    user, old = ids["users"]["owner@aurora.test"], _hash(owner_engine)
    outcome: dict = {}

    def login():
        try:
            with app_engine.begin() as conn:
                outcome["session"] = conn.execute(ISSUE, {"u": user, "verified": old, "h": "t-late"}).scalar()
        except DBAPIError as exc:
            outcome["refused"] = _refusal(exc)

    with tenant_tx(app_engine, user_id=user) as conn:
        conn.execute(CHANGE, {"old": old, "new": hash_password(NEW_PASSWORD)})
        thread = threading.Thread(target=login)
        thread.start()
        wait_for(lambda: _waiting(owner_engine) >= 1)  # the login waits for the change
        assert outcome == {}
    thread.join(timeout=15)
    assert outcome == {"refused": "credentials_changed"}
    assert _sessions(owner_engine, user) == []


def test_login_first_then_password_change_revokes_the_new_session(app_engine, owner_engine, ids):
    user, old = ids["users"]["owner@aurora.test"], _hash(owner_engine)
    outcome: dict = {}

    def change():
        try:
            with tenant_tx(app_engine, user_id=user) as conn:
                outcome["revoked"] = conn.execute(
                    CHANGE, {"old": old, "new": hash_password(NEW_PASSWORD)}).scalar()
        except DBAPIError as exc:
            outcome["refused"] = _refusal(exc)

    with app_engine.begin() as conn:
        assert conn.execute(ISSUE, {"u": user, "verified": old, "h": "t-early"}).scalar() is not None
        thread = threading.Thread(target=change)
        thread.start()
        wait_for(lambda: _waiting(owner_engine) >= 1)  # the change waits for the login
        assert outcome == {}
    thread.join(timeout=15)
    assert outcome == {"revoked": 1}
    assert _sessions(owner_engine, user) == [("t-early", True)]
    assert _hash(owner_engine) != old


def test_session_issuance_rules(app_engine, worker_engine, owner_engine, ids):
    user, current = ids["users"]["owner@aurora.test"], _hash(owner_engine)
    other = ids["users"]["owner@boreal.test"]
    # Wrong hash, another user's hash, unknown user, missing values: nothing issued.
    for params in ({"u": user, "verified": hash_password(TEST_PASSWORD), "h": "t1"},
                   {"u": user, "verified": current[:-1] + ("A" if current[-1] != "A" else "B"), "h": "t2"},
                   {"u": "00000000-0000-0000-0000-000000000000", "verified": current, "h": "t3"},
                   {"u": user, "verified": None, "h": "t4"}):
        with pytest.raises(DBAPIError) as refused, app_engine.begin() as conn:
            conn.execute(ISSUE, params)
        assert _refusal(refused.value) == "credentials_changed"
    # A deactivated account gets no session even with the right hash.
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_active = false WHERE id = :u"), {"u": other})
    with pytest.raises(DBAPIError) as refused, app_engine.begin() as conn:
        conn.execute(ISSUE, {"u": other, "verified": _hash(owner_engine, "owner@boreal.test"), "h": "t5"})
    assert _refusal(refused.value) == "credentials_changed"
    assert _sessions(owner_engine, user) == [] and _sessions(owner_engine, other) == []

    # The function is the only way in: no direct INSERT, nothing for the worker.
    with pytest.raises(ProgrammingError), tenant_tx(app_engine, user_id=user) as conn:
        conn.execute(text("INSERT INTO sessions (user_id, token_hash, csrf_token, expires_at)"
                          " VALUES (:u, 'direct', 'c', now() + interval '1 hour')"), {"u": user})
    with pytest.raises(ProgrammingError), worker_engine.begin() as conn:
        conn.execute(ISSUE, {"u": user, "verified": current, "h": "t6"})

    # Two logins of the same user do not wait for each other.
    with app_engine.begin() as first, app_engine.begin() as second:
        first.execute(ISSUE, {"u": user, "verified": current, "h": "t7"})
        second.execute(text("SET LOCAL lock_timeout = '2s'"))
        second.execute(ISSUE, {"u": user, "verified": current, "h": "t8"})
    assert _sessions(owner_engine, user) == [("t7", False), ("t8", False)]


# --- ACC-R1, through the API ----------------------------------------------------


def test_api_password_change_wins_over_a_login_that_already_verified(app, alice, bob, owner_engine, ids, monkeypatch, caplog):
    """The login has verified the old password and is about to issue its
    session when the change commits."""
    caplog.set_level("DEBUG")
    old_hash = _hash(owner_engine)
    verified, resume = threading.Event(), threading.Event()
    original = routes_auth.verify_password
    stale, result = ApiClient(app), {}

    def paused(stored, supplied):
        valid = original(stored, supplied)
        if supplied == TEST_PASSWORD and stored == old_hash and not verified.is_set():
            verified.set()
            assert resume.wait(15)
        return valid

    monkeypatch.setattr(routes_auth, "verify_password", paused)
    thread = threading.Thread(target=lambda: result.update(response=stale.login("owner@aurora.test", TEST_PASSWORD)))
    thread.start()
    try:
        assert verified.wait(10)
        changed = alice.post("/api/v1/auth/password",
                             json={"current_password": TEST_PASSWORD, "new_password": NEW_PASSWORD})
        assert changed.status_code == 200 and changed.json()["revoked_sessions"] == 1
    finally:
        resume.set()
        thread.join(15)
    response = result["response"]
    # The same answer as for a wrong password, no cookie, no session row.
    assert (response.status_code, error_code(response)) == (401, "invalid_credentials")
    assert "set-cookie" not in response.headers
    assert stale.get("/api/v1/auth/me").status_code == 401
    user = ids["users"]["owner@aurora.test"]
    assert [revoked for _, revoked in _sessions(owner_engine, user)] == [True]  # alice's own, revoked
    # New password works, old one does not, nobody else is affected.
    assert ApiClient(app).login("owner@aurora.test", NEW_PASSWORD).status_code == 200
    assert ApiClient(app).login("owner@aurora.test", TEST_PASSWORD).status_code == 401
    assert bob.get("/api/v1/auth/me").status_code == 200
    for secret in (old_hash, _hash(owner_engine), TEST_PASSWORD, NEW_PASSWORD):
        assert secret not in caplog.text and secret not in response.text


def test_api_login_wins_and_the_password_change_revokes_its_session(app, alice, bob, owner_engine, ids, monkeypatch):
    """The login has issued its session but not committed when the change
    arrives: the change waits, then revokes that session too."""
    issued, resume = threading.Event(), threading.Event()
    original = routes_auth._me_payload
    fresh, result = ApiClient(app), {}

    def paused(conn, user_id, csrf_token):
        if not issued.is_set():  # the first call after arming: the login under test
            issued.set()
            assert resume.wait(15)
        return original(conn, user_id, csrf_token)

    monkeypatch.setattr(routes_auth, "_me_payload", paused)
    login = threading.Thread(
        target=lambda: result.update(login=fresh.login("owner@aurora.test", TEST_PASSWORD)))
    change = threading.Thread(target=lambda: result.update(change=alice.post(
        "/api/v1/auth/password", json={"current_password": TEST_PASSWORD, "new_password": NEW_PASSWORD})))
    login.start()
    try:
        assert issued.wait(10)
        change.start()
        wait_for(lambda: _waiting(owner_engine) >= 1)  # blocked behind the login
        assert "change" not in result
    finally:
        resume.set()
        login.join(15)
        change.join(15)
    assert result["login"].status_code == 200
    assert result["change"].status_code == 200
    assert result["change"].json()["revoked_sessions"] == 2  # alice's and the new one
    # The session that login just handed out is already dead.
    assert fresh.get("/api/v1/auth/me").status_code == 401
    assert fresh.get(f"/api/v1/orgs/{ids['org_a']}/brands").status_code == 401
    assert all(revoked for _, revoked in _sessions(owner_engine, ids["users"]["owner@aurora.test"]))
    assert ApiClient(app).login("owner@aurora.test", NEW_PASSWORD).status_code == 200
    assert bob.get("/api/v1/auth/me").status_code == 200


def test_login_errors_are_unchanged(app, owner_engine):
    client = ApiClient(app)
    ok = client.login("owner@aurora.test")
    assert ok.status_code == 200 and "HttpOnly" in ok.headers["set-cookie"]
    assert client.get("/api/v1/auth/me").status_code == 200
    for email, password in (("owner@aurora.test", "wrong"), ("nobody@aurora.test", TEST_PASSWORD)):
        response = ApiClient(app).login(email, password)
        assert (response.status_code, error_code(response)) == (401, "invalid_credentials")
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_active = false WHERE email = 'viewer@aurora.test'"))
    inactive = ApiClient(app).login("viewer@aurora.test")
    assert (inactive.status_code, error_code(inactive)) == (401, "invalid_credentials")


# --- ACC-R2 ---------------------------------------------------------------------


def _invitation_state(owner_engine) -> tuple:
    with owner_engine.connect() as conn:
        return (
            list(conn.execute(text("SELECT t::text FROM invitations t ORDER BY created_at, id")).scalars()),
            list(conn.execute(text("SELECT t::text FROM audit_events t ORDER BY created_at, id")).scalars()),
        )


@pytest.mark.parametrize("existing_role", ["owner", "admin"])
def test_admin_cannot_replace_an_invitation_it_could_not_revoke(
    existing_role, alice, client_for, app, owner_engine, ids,
):
    org = ids["org_a"]
    add_user(owner_engine, "admin@aurora.test", org, "admin")
    admin = client_for("admin@aurora.test")
    original = invite(alice, org, "future@aurora.test", existing_role).json()
    before = _invitation_state(owner_engine)

    for role in ("viewer", "reviewer", "editor"):
        refused = invite(admin, org, "FUTURE@aurora.test", role)
        assert (refused.status_code, error_code(refused)) == (403, "invitation_role_not_allowed"), role
    assert error_code(admin.post(f"{invitations_url(org)}/{original['id']}/revoke")) == "invitation_role_not_allowed"

    # Nothing moved: the invitation, its token and the audit trail.
    assert _invitation_state(owner_engine) == before
    preview = ApiClient(app).post(LOOKUP, json={"token": original["token"]})
    assert preview.status_code == 200 and preview.json()["role"] == existing_role
    listed = alice.get(invitations_url(org)).json()["items"]
    assert [(i["id"], i["status"], i["role"]) for i in listed] == [(original["id"], "pending", existing_role)]

    # Past its expiry it is still an open record the administrator may not replace.
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE invitations SET expires_at = now() - interval '1 hour'"))
    assert error_code(invite(admin, org, "future@aurora.test", "viewer")) == "invitation_role_not_allowed"
    # An owner may.
    assert invite(alice, org, "future@aurora.test", "viewer").status_code == 201


def test_authorized_replacement_invalidates_the_previous_token_and_is_audited(
    alice, client_for, app, owner_engine, ids,
):
    org = ids["org_a"]
    add_user(owner_engine, "admin@aurora.test", org, "admin")
    admin = client_for("admin@aurora.test")
    by_owner = invite(alice, org, "helper@aurora.test", "editor").json()

    # An administrator may replace an invitation to a role it manages.
    by_admin = invite(admin, org, "helper@aurora.test", "viewer")
    assert by_admin.status_code == 201
    old = ApiClient(app).post(LOOKUP, json={"token": by_owner["token"]})
    assert (old.status_code, error_code(old)) == (410, "invitation_revoked")
    assert ApiClient(app).post(LOOKUP, json={"token": by_admin.json()["token"]}).json()["role"] == "viewer"

    # An owner may replace anything, including with a higher role.
    by_owner_again = invite(alice, org, "helper@aurora.test", "admin")
    assert by_owner_again.status_code == 201
    assert error_code(ApiClient(app).post(LOOKUP, json={"token": by_admin.json()["token"]})) == "invitation_revoked"

    assert audit_actions(owner_engine, org, "invitation.") == [
        "invitation.created", "invitation.revoked", "invitation.created",
        "invitation.revoked", "invitation.created"]
    with owner_engine.connect() as conn:
        rows = [tuple(r) for r in conn.execute(text(
            "SELECT role, status, revoked_reason FROM invitations ORDER BY created_at, id"))]
        replaced = conn.execute(text(
            "SELECT actor_label, entity_id::text, data FROM audit_events"
            " WHERE action = 'invitation.revoked' ORDER BY created_at, id LIMIT 1")).one()
        everything = " ".join(conn.execute(text("SELECT data::text FROM audit_events")).scalars())
    assert rows == [("editor", "revoked", "replaced"), ("viewer", "revoked", "replaced"), ("admin", "pending", None)]
    assert tuple(replaced) == ("admin@aurora.test", by_owner["id"],
                               {"email": "helper@aurora.test", "role": "editor", "reason": "replaced"})
    assert by_owner["token"] not in everything and token_digest(by_owner["token"]) not in everything


@pytest.mark.parametrize("first", ["owner_invites_first", "admin_invites_first"])
def test_concurrent_invitations_for_one_address_follow_the_rule(first, app_engine, owner_engine, ids):
    """The first creation is held open; the second waits on the organization
    lock and is then judged against what the first one committed."""
    org, owner = ids["org_a"], ids["users"]["owner@aurora.test"]
    admin = add_user(owner_engine, "admin@aurora.test", org, "admin")
    create = text("SELECT * FROM invitation_create('race@aurora.test', :role, :h, 72)")
    actors = {"owner": (owner, "owner", "a" * 64), "admin": (admin, "viewer", "b" * 64)}
    early, late = ("owner", "admin") if first == "owner_invites_first" else ("admin", "owner")
    outcome: dict = {}

    def second():
        user, role, digest = actors[late]
        try:
            with tenant_tx(app_engine, user_id=user, org_id=org) as conn:
                conn.execute(create, {"role": role, "h": digest})
            outcome["result"] = "created"
        except DBAPIError as exc:
            outcome["result"] = _refusal(exc)

    user, role, digest = actors[early]
    with tenant_tx(app_engine, user_id=user, org_id=org) as conn:
        conn.execute(create, {"role": role, "h": digest})
        thread = threading.Thread(target=second)
        thread.start()
        wait_for(lambda: _waiting(owner_engine) >= 1)
        assert outcome == {}
    thread.join(timeout=15)
    with owner_engine.connect() as conn:
        rows = [tuple(r) for r in conn.execute(text(
            "SELECT role, status FROM invitations ORDER BY created_at, id"))]
    if first == "owner_invites_first":
        # The administrator cannot displace the owner's invitation.
        assert outcome == {"result": "invitation_role_not_allowed"}
        assert rows == [("owner", "pending")]
    else:
        # The owner replaces the administrator's invitation.
        assert outcome == {"result": "created"}
        assert rows == [("viewer", "revoked"), ("owner", "pending")]


# --- Migration 0011 on a database that already holds account data ---------------

UPGRADE_DB = "glowlabs_test_upgrade_0010"


def _privilege(engine) -> tuple:
    with engine.connect() as conn:
        return tuple(conn.execute(text(
            "SELECT has_table_privilege('glowlabs_app', 'sessions', 'INSERT'),"
            " to_regprocedure('auth_issue_session(uuid, text, text, text, integer)') IS NOT NULL,"
            " (SELECT md5(prosrc) FROM pg_proc WHERE proname = 'invitation_create')")).one())


def test_upgrade_from_0010_keeps_data_and_closes_both_gaps(settings):
    provision(settings, UPGRADE_DB, drop=True)
    owner = create_engine(settings.db_url("migrator", UPGRADE_DB))
    app_engine = make_engine(settings, "app", UPGRADE_DB)
    try:
        upgrade(settings, UPGRADE_DB, "0010")
        with owner.begin() as conn:
            ids = seed(conn, TEST_PASSWORD)
            org, alice = ids["orgs"]["aurora-studio"], ids["users"]["owner@aurora.test"]
            admin = conn.execute(text(
                "INSERT INTO users (email, display_name, password_hash) VALUES ('admin@aurora.test', 'A', :h)"
                " RETURNING id"), {"h": hash_password(TEST_PASSWORD)}).scalar()
            conn.execute(text("INSERT INTO memberships (organization_id, user_id, role)"
                              " VALUES (:o, :u, 'admin')"), {"o": org, "u": admin})
        # Representative 0010 data: a session issued the old way, a revoked
        # member, a pending owner invitation.
        with tenant_tx(app_engine, user_id=alice, org_id=org) as conn:
            conn.execute(text("INSERT INTO sessions (user_id, token_hash, csrf_token, expires_at)"
                              " VALUES (:u, 'old-style', 'c', now() + interval '1 hour')"), {"u": alice})
            conn.execute(text("SELECT * FROM membership_change(:u, NULL, 'revoked')"),
                         {"u": ids["users"]["viewer@aurora.test"]})
            conn.execute(text("SELECT * FROM invitation_create('future@aurora.test', 'owner', :h, 72)"),
                         {"h": "c" * 64})
        at_0010 = _privilege(owner)
        assert at_0010[:2] == (True, False)

        def data():
            with owner.connect() as conn:
                return {t: list(conn.execute(text(f"SELECT x::text FROM {t} x ORDER BY 1")).scalars())
                        for t in ("users", "memberships", "sessions", "invitations", "audit_events")}

        before = data()
        # The defect, at 0010: the administrator replaces the owner invitation.
        with tenant_tx(app_engine, user_id=admin, org_id=org) as conn:
            nested = conn.begin_nested()
            conn.execute(text("SELECT * FROM invitation_create('future@aurora.test', 'viewer', :h, 72)"),
                         {"h": "d" * 64})
            nested.rollback()

        upgrade(settings, UPGRADE_DB, "head")
        assert data() == before  # no row touched
        with owner.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == HEAD
        after = _privilege(owner)
        assert after[:2] == (False, True) and after[2] != at_0010[2]
        with pytest.raises(DBAPIError) as refused, tenant_tx(app_engine, user_id=admin, org_id=org) as conn:
            conn.execute(text("SELECT * FROM invitation_create('future@aurora.test', 'viewer', :h, 72)"),
                         {"h": "d" * 64})
        assert _refusal(refused.value) == "invitation_role_not_allowed"
        with pytest.raises(ProgrammingError), tenant_tx(app_engine, user_id=alice) as conn:
            conn.execute(text("INSERT INTO sessions (user_id, token_hash, csrf_token, expires_at)"
                              " VALUES (:u, 'direct', 'c', now() + interval '1 hour')"), {"u": alice})
        # The session issued before the upgrade is still a valid session.
        with app_engine.begin() as conn:
            assert conn.execute(text("SELECT revoked_at FROM auth_find_session('old-style')")).one()[0] is None

        # Going back restores the 0010 definitions exactly (and so the defects:
        # see docs/accounts.md); coming forward again closes them.
        downgrade(settings, UPGRADE_DB, "0010")
        assert _privilege(owner) == at_0010 and data() == before
        upgrade(settings, UPGRADE_DB, "head")
        assert _privilege(owner) == after and data() == before
    finally:
        app_engine.dispose()
        owner.dispose()
        admin_engine = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
        with admin_engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{UPGRADE_DB}" WITH (FORCE)'))
        admin_engine.dispose()
