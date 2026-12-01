"""Controlled onboarding (F1-03, ADR-023): single-use, expiring invitations
created by an authorized administrator and delivered by hand. No real
address is used and nothing is sent anywhere."""

import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from account_helpers import (
    NEW_PASSWORD, add_user, audit_actions, error_code, invitations_url, invite, membership,
)
from conftest import TEST_PASSWORD, ApiClient, wait_for
from glowlabs.security import token_digest

LOOKUP, ACCEPT, REGISTER = (
    "/api/v1/invitations/lookup", "/api/v1/invitations/accept", "/api/v1/invitations/register")


def _register(app, token, password=NEW_PASSWORD, name="New Person"):
    return ApiClient(app).post(REGISTER, json={"token": token, "display_name": name, "password": password})


def _password_hash(owner_engine, email) -> str:
    with owner_engine.connect() as conn:
        return conn.execute(text("SELECT password_hash FROM users WHERE email = :e"), {"e": email}).scalar()


def test_invitation_token_is_shown_once_and_only_its_digest_is_stored(alice, owner_engine, ids, caplog):
    caplog.set_level("DEBUG")
    created = invite(alice, ids["org_a"], "New.Person@Aurora.test", "reviewer")
    assert created.status_code == 201
    body = created.json()
    token = body["token"]
    assert (body["email"], body["role"], body["status"]) == ("new.person@aurora.test", "reviewer", "pending")
    expires = datetime.fromisoformat(body["expires_at"])
    assert timedelta(hours=71) < expires - datetime.now(UTC) < timedelta(hours=73)
    assert len(token) >= 40

    with owner_engine.connect() as conn:
        stored = conn.execute(text("SELECT t::text FROM invitations t")).scalars().all()
        audit = conn.execute(text("SELECT data::text FROM audit_events WHERE action LIKE 'invitation.%'")).scalars().all()
        digest = conn.execute(text("SELECT token_hash FROM invitations")).scalar()
    assert digest == token_digest(token)
    assert token not in " ".join(stored) and token not in " ".join(audit) and digest not in " ".join(audit)
    assert token not in caplog.text
    listed = alice.get(invitations_url(ids["org_a"])).json()["items"]
    assert len(listed) == 1 and "token" not in listed[0] and "token_hash" not in listed[0]
    assert audit_actions(owner_engine, ids["org_a"], "invitation.") == ["invitation.created"]
    # Creating it sent nothing and created no account or membership.
    assert _password_hash(owner_engine, "new.person@aurora.test") is None


def test_new_person_sets_own_password_and_token_cannot_be_replayed(alice, app, owner_engine, ids):
    token = invite(alice, ids["org_a"], "new@aurora.test", "editor").json()["token"]
    anonymous = ApiClient(app)
    preview = anonymous.post(LOOKUP, json={"token": token})
    assert preview.status_code == 200
    assert preview.json() == {
        "organization_name": "Aurora Studio", "email": "new@aurora.test", "role": "editor",
        "expires_at": preview.json()["expires_at"], "account_exists": False}

    for bad in ({"token": token, "display_name": "N", "password": "short"},
                {"token": token, "display_name": "", "password": NEW_PASSWORD},
                {"token": token, "display_name": "N", "password": NEW_PASSWORD, "email": "other@aurora.test"},
                {"token": token, "display_name": "N", "password": NEW_PASSWORD, "role": "owner"}):
        assert anonymous.post(REGISTER, json=bad).status_code == 422
    assert _password_hash(owner_engine, "new@aurora.test") is None

    done = _register(app, token)
    assert done.status_code == 201 and done.json() == {"ok": True}
    assert "set-cookie" not in done.headers  # no session: the person signs in
    # Signs in with the password they chose; the role is the invited one.
    me = ApiClient(app).login("new@aurora.test", NEW_PASSWORD).json()
    assert [(m["organization_id"], m["role"]) for m in me["memberships"]] == [(str(ids["org_a"]), "editor")]
    stored = _password_hash(owner_engine, "new@aurora.test")
    assert stored.startswith("$argon2id$") and NEW_PASSWORD not in stored

    # Replay: every use of the same token is refused and changes nothing.
    for response in (_register(app, token, "another-password-entirely"),
                     anonymous.post(LOOKUP, json={"token": token}),
                     ApiClient(app, "owner@boreal.test").post(ACCEPT, json={"token": token})):
        assert (response.status_code, error_code(response)) == (410, "invitation_used")
    assert _password_hash(owner_engine, "new@aurora.test") == stored
    assert audit_actions(owner_engine, ids["org_a"], "invitation.") == [
        "invitation.created", "invitation.accepted"]
    with owner_engine.connect() as conn:
        data = conn.execute(text(
            "SELECT actor_label, data FROM audit_events WHERE action = 'invitation.accepted'")).one()
    assert tuple(data) == ("new@aurora.test", {"role": "editor", "account": "new"})


def test_existing_account_must_sign_in_and_its_password_is_never_reset(alice, app, owner_engine, ids):
    """owner@boreal.test already has an account. Holding the invitation link
    must not let anyone set that account's password or act as it."""
    token = invite(alice, ids["org_a"], "owner@boreal.test", "viewer").json()["token"]
    before = _password_hash(owner_engine, "owner@boreal.test")
    anonymous = ApiClient(app)
    assert anonymous.post(LOOKUP, json={"token": token}).json()["account_exists"] is True

    takeover = _register(app, token, "attacker-chosen-password")
    assert (takeover.status_code, error_code(takeover)) == (409, "account_exists")
    unauthenticated = anonymous.post(ACCEPT, json={"token": token})
    assert (unauthenticated.status_code, error_code(unauthenticated)) == (401, "unauthenticated")
    # Another signed-in account cannot take the invitation either.
    wrong = ApiClient(app, "viewer@aurora.test").post(ACCEPT, json={"token": token})
    assert (wrong.status_code, error_code(wrong)) == (403, "invitation_email_mismatch")
    assert _password_hash(owner_engine, "owner@boreal.test") == before
    assert ApiClient(app).login("owner@boreal.test", "attacker-chosen-password").status_code == 401
    assert membership(owner_engine, ids["org_a"], ids["users"]["owner@boreal.test"]) is None

    bob = ApiClient(app, "owner@boreal.test")
    no_csrf = bob.http.post(ACCEPT, json={"token": token}, headers={"X-CSRF-Token": ""})
    assert error_code(no_csrf) == "csrf_failed"
    accepted = bob.post(ACCEPT, json={"token": token})
    assert accepted.status_code == 200
    assert accepted.json() == {"ok": True, "organization_id": str(ids["org_a"]), "role": "viewer"}
    assert _password_hash(owner_engine, "owner@boreal.test") == before
    assert ApiClient(app).login("owner@boreal.test", TEST_PASSWORD).status_code == 200
    # Member of both now: viewer here, still owner there, nothing more.
    roles = {m["organization_slug"]: m["role"] for m in bob.get("/api/v1/auth/me").json()["memberships"]}
    assert roles == {"aurora-studio": "viewer", "boreal-media": "owner"}
    assert bob.get(f"/api/v1/orgs/{ids['org_a']}/brands").status_code == 200
    assert bob.get(f"/api/v1/orgs/{ids['org_a']}/members").status_code == 403
    assert error_code(bob.post(ACCEPT, json={"token": token})) == "invitation_used"


def test_expired_revoked_and_unknown_invitations(alice, bob, app, owner_engine, ids):
    org = ids["org_a"]
    anonymous = ApiClient(app)
    unknown = anonymous.post(LOOKUP, json={"token": "x" * 43})
    assert (unknown.status_code, error_code(unknown)) == (404, "invitation_invalid")
    assert error_code(_register(app, "x" * 43)) == "invitation_invalid"
    assert error_code(bob.post(ACCEPT, json={"token": "x" * 43})) == "invitation_invalid"
    assert anonymous.post(LOOKUP, json={"token": "short"}).status_code == 422

    expired = invite(alice, org, "late@aurora.test").json()
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE invitations SET expires_at = now() - interval '1 second' WHERE id = :i"),
                     {"i": expired["id"]})
    for response in (anonymous.post(LOOKUP, json={"token": expired["token"]}),
                     _register(app, expired["token"])):
        assert (response.status_code, error_code(response)) == (410, "invitation_expired")
    statuses = {i["email"]: i["status"] for i in alice.get(invitations_url(org)).json()["items"]}
    assert statuses == {"late@aurora.test": "expired"}
    assert _password_hash(owner_engine, "late@aurora.test") is None
    # The database refuses an expired token even if the API were bypassed.
    with pytest.raises(DBAPIError) as refused, owner_engine.begin() as conn:
        conn.execute(text("SELECT invitation_accept_new(:h, 'N', '$argon2id$x')"),
                     {"h": token_digest(expired["token"])})
    assert refused.value.orig.diag.message_primary == "invitation_expired"

    withdrawn = invite(alice, org, "gone@aurora.test").json()
    # Another organization cannot see or revoke it.
    assert bob.get(invitations_url(org)).status_code == 404
    foreign = bob.post(f"{invitations_url(ids['org_b'])}/{withdrawn['id']}/revoke")
    assert (foreign.status_code, error_code(foreign)) == (404, "invitation_not_found")
    revoked = alice.post(f"{invitations_url(org)}/{withdrawn['id']}/revoke")
    assert revoked.status_code == 200 and revoked.json()["status"] == "revoked"
    again = alice.post(f"{invitations_url(org)}/{withdrawn['id']}/revoke")
    assert (again.status_code, error_code(again)) == (409, "invitation_not_pending")
    for response in (anonymous.post(LOOKUP, json={"token": withdrawn["token"]}),
                     _register(app, withdrawn["token"])):
        assert (response.status_code, error_code(response)) == (410, "invitation_revoked")
    assert _password_hash(owner_engine, "gone@aurora.test") is None


def test_a_new_invitation_replaces_the_open_one_for_the_same_person(alice, app, owner_engine, ids):
    org = ids["org_a"]
    first = invite(alice, org, "person@aurora.test", "viewer").json()
    second = invite(alice, org, "PERSON@aurora.test", "editor").json()
    assert error_code(_register(app, first["token"])) == "invitation_revoked"
    with owner_engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT status, revoked_reason FROM invitations ORDER BY created_at")).all()
    assert [tuple(r) for r in rows] == [("revoked", "replaced"), ("pending", None)]
    assert _register(app, second["token"]).status_code == 201
    assert membership(owner_engine, org, _user_id(owner_engine, "person@aurora.test")) == ("editor", "active")
    # Now a member: inviting again is refused.
    member = invite(alice, org, "person@aurora.test")
    assert (member.status_code, error_code(member)) == (409, "already_member")


def _user_id(owner_engine, email):
    with owner_engine.connect() as conn:
        return conn.execute(text("SELECT id FROM users WHERE email = :e"), {"e": email}).scalar()


def test_invitation_permissions_follow_the_role_matrix(alice, client_for, app, owner_engine, ids):
    org = ids["org_a"]
    add_user(owner_engine, "admin@aurora.test", org, "admin")
    former_owner = add_user(owner_engine, "former@aurora.test", org, "owner", status="revoked")
    for email in ("editor@aurora.test", "viewer@aurora.test"):
        client = client_for(email)
        assert error_code(invite(client, org, "x@aurora.test", "viewer")) == "forbidden"
        assert client.get(invitations_url(org)).status_code == 403
    admin = client_for("admin@aurora.test")
    for role in ("owner", "admin"):
        denied = invite(admin, org, "boss@aurora.test", role)
        assert (denied.status_code, error_code(denied)) == (403, "invitation_role_not_allowed")
    # Bringing a former owner back is an owner's decision, whatever the role.
    assert error_code(invite(admin, org, "former@aurora.test", "viewer")) == "invitation_role_not_allowed"
    assert invite(admin, org, "helper@aurora.test", "editor").status_code == 201
    # An administrator cannot withdraw an invitation to a role above its own.
    high = invite(alice, org, "boss@aurora.test", "admin").json()
    assert error_code(admin.post(f"{invitations_url(org)}/{high['id']}/revoke")) == "invitation_role_not_allowed"
    assert invite(alice, org, "bad address", "viewer").status_code == 422
    assert invite(alice, org, "x@aurora.test", "superuser").status_code == 422

    # A former member who accepts is reactivated with the invited role.
    token = invite(alice, org, "former@aurora.test", "reviewer").json()["token"]
    accepted = ApiClient(app, "former@aurora.test").post(ACCEPT, json={"token": token})
    assert accepted.status_code == 200
    assert membership(owner_engine, org, former_owner) == ("reviewer", "active")


def test_public_endpoints_reject_foreign_origins(alice, app, ids):
    token = invite(alice, ids["org_a"], "new@aurora.test").json()["token"]
    evil = {"Origin": "https://evil.example"}
    client = ApiClient(app)
    assert error_code(client.http.post(LOOKUP, json={"token": token}, headers=evil)) == "origin_not_allowed"
    register = client.http.post(
        REGISTER, json={"token": token, "display_name": "N", "password": NEW_PASSWORD}, headers=evil)
    assert error_code(register) == "origin_not_allowed"
    assert client.post(LOOKUP, json={"token": token}).status_code == 200


def test_concurrent_acceptance_creates_exactly_one_account(alice, app, owner_engine, ids):
    token = invite(alice, ids["org_a"], "race@aurora.test").json()["token"]
    barrier, results = threading.Barrier(4), []

    def attempt(n):
        barrier.wait()
        results.append(_register(app, token, f"password-number-{n}-long").status_code)

    threads = [threading.Thread(target=attempt, args=(n,)) for n in range(4)]
    [t.start() for t in threads]
    [t.join(timeout=60) for t in threads]
    assert sorted(results)[0] == 201 and results.count(201) == 1
    assert set(results) - {201} <= {409, 410}
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM users WHERE email = 'race@aurora.test'")).scalar() == 1
        assert conn.execute(text(
            "SELECT count(*) FROM memberships m JOIN users u ON u.id = m.user_id"
            " WHERE u.email = 'race@aurora.test'")).scalar() == 1
        assert conn.execute(text(
            "SELECT count(*) FROM audit_events WHERE action = 'invitation.accepted'")).scalar() == 1


def test_second_acceptance_waits_for_the_first_and_is_then_refused(alice, app_engine, owner_engine, ids):
    """Deterministic version: the first acceptance is held open."""
    token = invite(alice, ids["org_a"], "held@aurora.test").json()["token"]
    call = text("SELECT invitation_accept_new(:h, 'Held', '$argon2id$synthetic')")
    outcome: dict = {}

    def second():
        try:
            with app_engine.begin() as conn:
                outcome["user"] = conn.execute(call, {"h": token_digest(token)}).scalar()
        except DBAPIError as exc:
            outcome["refused"] = exc.orig.diag.message_primary

    with app_engine.begin() as conn:
        first_user = conn.execute(call, {"h": token_digest(token)}).scalar()
        thread = threading.Thread(target=second)
        thread.start()
        wait_for(lambda: _waiting(owner_engine) >= 1)
        assert outcome == {}
    thread.join(timeout=15)
    assert outcome == {"refused": "invitation_used"}
    assert membership(owner_engine, ids["org_a"], first_user) == ("editor", "active")

    # Rolled back instead of committed: the invitation is still usable.
    token = invite(alice, ids["org_a"], "undone@aurora.test").json()["token"]
    with pytest.raises(RuntimeError), app_engine.begin() as conn:
        conn.execute(call, {"h": token_digest(token)})
        raise RuntimeError("abort")
    with app_engine.begin() as conn:
        assert conn.execute(call, {"h": token_digest(token)}).scalar() is not None


def _waiting(owner_engine) -> int:
    with owner_engine.connect() as conn:
        return conn.execute(text("SELECT count(*) FROM pg_locks WHERE NOT granted")).scalar()
