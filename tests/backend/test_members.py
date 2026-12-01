"""Membership administration (F1-03): listing, role and status changes, the
role matrix, tenant isolation, the last-owner rule (also under concurrency)
and the effect of a revocation on sessions that were already signed in."""

import threading
from itertools import product

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from account_helpers import add_user, audit_actions, error_code, membership, members_url
from conftest import wait_for
from glowlabs.db.engine import tenant_tx
from glowlabs.domain import accounts
from glowlabs.domain.permissions import ROLES


def _refusal(exc_info) -> str:
    return exc_info.value.orig.diag.message_primary


def _change(engine, actor, org, target, role=None, status=None):
    with tenant_tx(engine, user_id=actor, org_id=org) as conn:
        return conn.execute(
            text("SELECT * FROM membership_change(:u, :r, :s)"), {"u": target, "r": role, "s": status}
        ).mappings().one()


def test_owner_lists_members_of_own_organization_only(alice, bob, ids):
    body = alice.get(members_url(ids["org_a"])).json()
    assert [m["email"] for m in body["items"]] == [
        "editor@aurora.test", "owner@aurora.test", "viewer@aurora.test"]
    assert body["invitable_roles"] == list(ROLES)
    me = next(m for m in body["items"] if m["is_self"])
    assert (me["email"], me["role"], me["status"]) == ("owner@aurora.test", "owner", "active")
    assert all(set(m) >= {"user_id", "display_name", "assignable_roles", "user_active"} for m in body["items"])
    assert "password_hash" not in str(body)

    # The other tenant sees only its own member, and neither can reach across.
    assert [m["email"] for m in bob.get(members_url(ids["org_b"])).json()["items"]] == ["owner@boreal.test"]
    assert bob.get(members_url(ids["org_a"])).status_code == 404
    target = ids["users"]["editor@aurora.test"]
    across = bob.patch(members_url(ids["org_a"], target), json={"role": "viewer"})
    assert (across.status_code, error_code(across)) == (404, "organization_not_found")
    # Through its own organization the foreign user simply is not a member.
    own = bob.patch(members_url(ids["org_b"], target), json={"role": "viewer"})
    assert (own.status_code, error_code(own)) == (404, "member_not_found")


def test_only_owners_and_admins_may_read_or_manage(client_for, owner_engine, ids):
    add_user(owner_engine, "admin@aurora.test", ids["org_a"], "admin")
    add_user(owner_engine, "reviewer@aurora.test", ids["org_a"], "reviewer")
    target = ids["users"]["viewer@aurora.test"]
    for email in ("editor@aurora.test", "reviewer@aurora.test", "viewer@aurora.test"):
        client = client_for(email)
        assert client.get(members_url(ids["org_a"])).status_code == 403
        denied = client.patch(members_url(ids["org_a"], target), json={"role": "editor"})
        assert (denied.status_code, error_code(denied)) == (403, "forbidden")
        assert "member:read" not in client.me["memberships"][0]["permissions"]
    admin = client_for("admin@aurora.test")
    listed = admin.get(members_url(ids["org_a"])).json()
    assert listed["invitable_roles"] == ["editor", "reviewer", "viewer"]
    by_email = {m["email"]: m["assignable_roles"] for m in listed["items"]}
    assert by_email["owner@aurora.test"] == [] and by_email["admin@aurora.test"] == []
    assert by_email["viewer@aurora.test"] == ["editor", "reviewer", "viewer"]
    assert membership(owner_engine, ids["org_a"], target) == ("viewer", "active")


def test_database_and_api_agree_on_the_role_matrix(owner_engine):
    with owner_engine.connect() as conn:
        for actor, current, new in product(ROLES, (*ROLES, None), ROLES):
            in_db = conn.execute(
                text("SELECT membership_may_assign(:a, :c, :n)"), {"a": actor, "c": current, "n": new}
            ).scalar()
            assert in_db == accounts.may_assign(actor, current, new), (actor, current, new)
        assert conn.execute(text("SELECT membership_may_assign(NULL, 'viewer', 'viewer')")).scalar() is False


@pytest.mark.parametrize("actor_role", ROLES)
def test_role_matrix_is_enforced_by_the_server(actor_role, client_for, owner_engine, ids):
    """Every actor role against every target role and every new role."""
    org = ids["org_a"]
    add_user(owner_engine, "actor@aurora.test", org, actor_role)
    actor = client_for("actor@aurora.test")
    for target_role in ROLES:
        target = add_user(owner_engine, f"target-{target_role}@aurora.test", org, target_role)
        for new_role in ROLES:
            response = actor.patch(members_url(org, target), json={"role": new_role})
            allowed = accounts.may_assign(actor_role, target_role, new_role)
            assert (response.status_code == 200) == allowed, (actor_role, target_role, new_role, response.text)
            if allowed:
                assert response.json()["role"] == new_role
                assert membership(owner_engine, org, target) == (new_role, "active")
                with owner_engine.begin() as conn:  # back to the starting role
                    conn.execute(text("UPDATE memberships SET role = :r WHERE user_id = :u"),
                                 {"r": target_role, "u": target})
            else:
                assert error_code(response) in ("forbidden", "member_change_not_allowed")
                assert membership(owner_engine, org, target) == (target_role, "active")
            # Revoking follows the same authority as changing the role.
            revoke = actor.patch(members_url(org, target), json={"status": "revoked"})
            may_revoke = accounts.may_assign(actor_role, target_role, target_role)
            assert (revoke.status_code == 200) == may_revoke
            with owner_engine.begin() as conn:
                conn.execute(text("UPDATE memberships SET status = 'active' WHERE user_id = :u"), {"u": target})


def test_admin_cannot_escalate_or_touch_owners_and_admins(client_for, owner_engine, ids):
    org = ids["org_a"]
    admin_id = add_user(owner_engine, "admin@aurora.test", org, "admin")
    other_admin = add_user(owner_engine, "admin2@aurora.test", org, "admin")
    former_owner = add_user(owner_engine, "former@aurora.test", org, "owner", status="revoked")
    admin = client_for("admin@aurora.test")
    attempts = [
        (admin_id, {"role": "owner"}),                       # promote self
        (ids["users"]["owner@aurora.test"], {"role": "viewer"}),
        (ids["users"]["owner@aurora.test"], {"status": "revoked"}),
        (other_admin, {"status": "revoked"}),
        (ids["users"]["editor@aurora.test"], {"role": "admin"}),
        (ids["users"]["editor@aurora.test"], {"role": "owner"}),
        (former_owner, {"status": "active"}),                # bring an owner back
    ]
    for target, body in attempts:
        response = admin.patch(members_url(org, target), json=body)
        assert (response.status_code, error_code(response)) == (403, "member_change_not_allowed"), body
    assert membership(owner_engine, org, admin_id) == ("admin", "active")
    assert membership(owner_engine, org, former_owner) == ("owner", "revoked")
    assert audit_actions(owner_engine, org, "member.") == []
    # What an administrator may do.
    ok = admin.patch(members_url(org, ids["users"]["editor@aurora.test"]), json={"role": "reviewer"})
    assert ok.status_code == 200 and ok.json()["role"] == "reviewer"


def test_changes_are_audited_and_validated(alice, owner_engine, ids):
    org, target = ids["org_a"], ids["users"]["editor@aurora.test"]
    assert alice.patch(members_url(org, target), json={"role": "reviewer"}).status_code == 200
    assert alice.patch(members_url(org, target), json={"status": "revoked"}).json()["status"] == "revoked"
    assert alice.patch(members_url(org, target), json={"status": "active", "role": "editor"}).status_code == 200
    # No change: accepted, nothing written.
    same = alice.patch(members_url(org, target), json={"role": "editor"})
    assert same.status_code == 200
    assert audit_actions(owner_engine, org, "member.") == [
        "member.role_changed", "member.revoked", "member.reactivated"]
    with owner_engine.connect() as conn:
        event = conn.execute(text(
            "SELECT actor_label, entity_type, entity_id, data FROM audit_events"
            " WHERE action = 'member.revoked'")).one()
        updated = conn.execute(text(
            "SELECT updated_by, updated_at IS NOT NULL FROM memberships WHERE user_id = :u"),
            {"u": target}).one()
    assert (event.actor_label, event.entity_type, event.entity_id) == ("owner@aurora.test", "membership", target)
    assert event.data == {"role_from": "reviewer", "role_to": "reviewer",
                          "status_from": "active", "status_to": "revoked"}
    assert tuple(updated) == (ids["users"]["owner@aurora.test"], True)

    for body in ({}, {"role": "superuser"}, {"status": "deleted"}, {"role": "viewer", "organization_id": str(org)}):
        assert alice.patch(members_url(org, target), json=body).status_code == 422, body
    missing = alice.patch(members_url(org, "00000000-0000-0000-0000-000000000000"), json={"role": "viewer"})
    assert (missing.status_code, error_code(missing)) == (404, "member_not_found")
    del alice.http.headers["X-CSRF-Token"]
    assert error_code(alice.patch(members_url(org, target), json={"role": "viewer"})) == "csrf_failed"
    # Members are never deleted: there is no such operation.
    assert alice.delete(members_url(org, target)).status_code == 405


def test_last_active_owner_cannot_be_removed_or_demoted(alice, client_for, owner_engine, ids):
    org, owner = ids["org_a"], ids["users"]["owner@aurora.test"]
    for body in ({"role": "admin"}, {"status": "revoked"}, {"role": "viewer", "status": "revoked"}):
        response = alice.patch(members_url(org, owner), json=body)
        assert (response.status_code, error_code(response)) == (409, "last_owner"), body
    assert membership(owner_engine, org, owner) == ("owner", "active")

    # A second owner whose account is deactivated does not count.
    second = add_user(owner_engine, "owner2@aurora.test", org, "owner")
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_active = false WHERE id = :u"), {"u": second})
    assert error_code(alice.patch(members_url(org, owner), json={"role": "admin"})) == "last_owner"
    # Nor does a revoked one.
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_active = true WHERE id = :u"), {"u": second})
        conn.execute(text("UPDATE memberships SET status = 'revoked' WHERE user_id = :u"), {"u": second})
    assert error_code(alice.patch(members_url(org, owner), json={"status": "revoked"})) == "last_owner"

    # With a second active owner, stepping down works, and then the remaining
    # owner is the last one.
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE memberships SET status = 'active' WHERE user_id = :u"), {"u": second})
    stepped = alice.patch(members_url(org, owner), json={"role": "editor"})
    assert stepped.status_code == 200 and stepped.json()["role"] == "editor"
    assert stepped.json()["assignable_roles"] == []
    assert alice.get(members_url(org)).status_code == 403  # no longer an owner
    last = client_for("owner2@aurora.test").patch(members_url(org, second), json={"status": "revoked"})
    assert error_code(last) == "last_owner"

    # The rule is a database rule: it also holds for the schema owner.
    with pytest.raises(DBAPIError) as refused, owner_engine.begin() as conn:
        conn.execute(text("UPDATE memberships SET role = 'viewer' WHERE user_id = :u"), {"u": second})
    assert _refusal(refused) == "last_owner"


@pytest.mark.parametrize("scenario", ["each_demotes_the_other", "both_step_down"])
def test_concurrent_owner_changes_leave_one_owner(scenario, app_engine, owner_engine, ids):
    """Two owners act at the same moment. The first transaction is held open
    so the second one is known to be waiting, not just lucky."""
    org, first = ids["org_a"], ids["users"]["owner@aurora.test"]
    second = add_user(owner_engine, "owner2@aurora.test", org, "owner")
    targets = (second, first) if scenario == "each_demotes_the_other" else (first, second)
    outcome: dict = {}

    def late():
        try:
            outcome["row"] = _change(app_engine, second, org, targets[1], role="editor")
        except DBAPIError as exc:
            outcome["refused"] = exc.orig.diag.message_primary

    with tenant_tx(app_engine, user_id=first, org_id=org) as conn:
        conn.execute(text("SELECT * FROM membership_change(:u, 'editor', NULL)"), {"u": targets[0]})
        thread = threading.Thread(target=late)
        thread.start()
        wait_for(lambda: _waiting(owner_engine) >= 1)
        assert outcome == {}  # blocked behind the first change
    thread.join(timeout=15)
    # each_demotes_the_other: the second actor is no longer an owner.
    # both_step_down: the second actor would be the last owner.
    assert outcome == {"refused": "forbidden" if scenario == "each_demotes_the_other" else "last_owner"}
    with owner_engine.connect() as conn:
        owners = conn.execute(text(
            "SELECT count(*) FROM memberships WHERE organization_id = :o AND role = 'owner'"
            " AND status = 'active'"), {"o": org}).scalar()
    assert owners == 1


def _waiting(owner_engine) -> int:
    with owner_engine.connect() as conn:
        # pg_locks, not pg_stat_activity: the latter hides other roles' sessions.
        # A row-lock wait is a transaction-id lock, which belongs to no database.
        return conn.execute(text("SELECT count(*) FROM pg_locks WHERE NOT granted")).scalar()


def test_concurrent_api_requests_never_remove_every_owner(client_for, owner_engine, ids):
    org, first = ids["org_a"], ids["users"]["owner@aurora.test"]
    second = add_user(owner_engine, "owner2@aurora.test", org, "owner")
    for _ in range(3):
        clients = [client_for("owner@aurora.test"), client_for("owner2@aurora.test")]
        barrier, codes = threading.Barrier(2), []

        def step_down(client, user):
            barrier.wait()
            codes.append(client.patch(members_url(org, user), json={"status": "revoked"}).status_code)

        threads = [threading.Thread(target=step_down, args=pair) for pair in zip(clients, (first, second))]
        [t.start() for t in threads]
        [t.join(timeout=30) for t in threads]
        assert sorted(codes) == [200, 409]
        with owner_engine.begin() as conn:
            assert conn.execute(text(
                "SELECT count(*) FROM memberships WHERE organization_id = :o AND role = 'owner'"
                " AND status = 'active'"), {"o": org}).scalar() == 1
            conn.execute(text("UPDATE memberships SET status = 'active' WHERE organization_id = :o"), {"o": org})


def test_revocation_ends_access_of_sessions_that_were_already_signed_in(alice, client_for, ids):
    org, editor_id = ids["org_a"], ids["users"]["editor@aurora.test"]
    editor = client_for("editor@aurora.test")
    brands = f"/api/v1/orgs/{org}/brands"
    assert editor.get(brands).status_code == 200

    assert alice.patch(members_url(org, editor_id), json={"status": "revoked"}).status_code == 200

    # Same cookie, no new login: every organization route is closed at once.
    for method, path, body in (
        ("get", brands, None),
        ("post", brands, {"name": "After revocation", "slug": "after-revocation"}),
        ("get", f"/api/v1/orgs/{org}/jobs", None),
        ("get", f"/api/v1/orgs/{org}/brands/{ids['brand_a']}", None),
    ):
        response = getattr(editor, method)(path, **({"json": body} if body else {}))
        assert (response.status_code, error_code(response)) == (404, "organization_not_found"), path
    # The account itself still works; it just has no organization any more.
    me = editor.get("/api/v1/auth/me")
    assert me.status_code == 200 and me.json()["memberships"] == []
    listed = {m["email"]: m["status"] for m in alice.get(members_url(org)).json()["items"]}
    assert listed["editor@aurora.test"] == "revoked"

    # Reactivation gives access back, again without a new login.
    assert alice.patch(members_url(org, editor_id), json={"status": "active"}).status_code == 200
    assert editor.get(brands).status_code == 200


def test_revoked_administrator_is_refused_by_the_database_itself(app_engine, owner_engine, ids):
    org = ids["org_a"]
    admin = add_user(owner_engine, "admin@aurora.test", org, "admin", status="revoked")
    victim = ids["users"]["viewer@aurora.test"]
    with pytest.raises(DBAPIError) as refused:
        _change(app_engine, admin, org, victim, role="editor")
    assert _refusal(refused) == "forbidden"
    with pytest.raises(DBAPIError) as refused, tenant_tx(app_engine, user_id=admin, org_id=org) as conn:
        conn.execute(text("SELECT * FROM org_members_list()"))
    assert _refusal(refused) == "forbidden"
    # Nor does a revoked membership make the organization visible through RLS.
    with tenant_tx(app_engine, user_id=admin) as conn:
        assert conn.execute(text("SELECT count(*) FROM organizations")).scalar() == 0
    # No tenant context at all.
    with pytest.raises(DBAPIError) as refused, app_engine.begin() as conn:
        conn.execute(text("SELECT * FROM membership_change(:u, 'viewer', NULL)"), {"u": victim})
    assert _refusal(refused) == "forbidden"
    # A member of another organization acting on this one.
    with pytest.raises(DBAPIError) as refused:
        _change(app_engine, ids["users"]["owner@boreal.test"], org, victim, role="editor")
    assert _refusal(refused) == "forbidden"


def test_runtime_roles_cannot_write_identity_tables_directly(app_engine, worker_engine, ids):
    org, owner = ids["org_a"], ids["users"]["owner@aurora.test"]
    statements = (
        "UPDATE memberships SET role = 'owner'",
        "INSERT INTO memberships (organization_id, user_id, role) VALUES (app_current_org(), app_current_user(), 'owner')",
        "DELETE FROM memberships",
        "UPDATE users SET password_hash = 'x'",
        "DELETE FROM users",
        "INSERT INTO invitations (organization_id, email, role, token_hash, expires_at, created_by)"
        " VALUES (app_current_org(), 'x@aurora.test', 'owner', repeat('a', 64), now(), app_current_user())",
        "SELECT token_hash FROM invitations",
        "SELECT invitation_take('x')",
        "SELECT account_admin_role()",
    )
    for statement in statements:
        with pytest.raises(ProgrammingError), tenant_tx(app_engine, user_id=owner, org_id=org) as conn:
            conn.execute(text(statement))
    # The worker has none of the account functions.
    for call in ("SELECT * FROM org_members_list()", "SELECT * FROM invitation_lookup('x')",
                 "SELECT auth_change_own_password('a', 'b')"):
        with pytest.raises(ProgrammingError), tenant_tx(worker_engine, user_id=owner, org_id=org) as conn:
            conn.execute(text(call))
