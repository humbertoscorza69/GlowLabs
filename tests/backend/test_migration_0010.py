"""Migration 0010 (account administration) on a database that already holds
data at 0009, and its downgrade policy (ADR-021): refused, changing nothing,
while a revoked membership or an invitation exists. Own disposable database."""

import psycopg
import pytest
from sqlalchemy import create_engine, text

from glowlabs.db.engine import make_engine, tenant_tx
from glowlabs.db.migrate import downgrade, upgrade
from glowlabs.db.provision import provision
from glowlabs.seed import seed
from test_migrations import HEAD

DATABASE = "glowlabs_test_upgrade_0009"
_OLD = {
    "users": "id, email, display_name, password_hash, is_active, created_at",
    "memberships": "organization_id, user_id, role, created_at",
    "sessions": "id, user_id, token_hash, csrf_token, created_at, expires_at, revoked_at",
    "organizations": "id, name, slug, created_at",
}


def _snapshot(engine) -> dict:
    with engine.connect() as conn:
        out = {table: list(conn.execute(text(
            f"SELECT row({columns})::text FROM {table} ORDER BY 1")).scalars()) for table, columns in _OLD.items()}
        out["revision"] = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
        out["policy"] = conn.execute(text(
            "SELECT pg_get_expr(polqual, polrelid) FROM pg_policy WHERE polname = 'organizations_visible'")).scalar()
        out["columns"] = list(conn.execute(text(
            "SELECT table_name || '.' || column_name FROM information_schema.columns"
            " WHERE table_schema = 'public' AND table_name IN ('users', 'memberships') ORDER BY 1")).scalars())
        out["functions"] = list(conn.execute(text(
            "SELECT proname FROM pg_proc WHERE pronamespace = 'public'::regnamespace ORDER BY 1")).scalars())
        out["tables"] = list(conn.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")).scalars())
    return out


@pytest.fixture(scope="module")
def db(settings):
    provision(settings, DATABASE, drop=True)
    owner = create_engine(settings.db_url("migrator", DATABASE))
    app = make_engine(settings, "app", DATABASE)
    upgrade(settings, DATABASE, "0009")
    with owner.begin() as conn:
        ids = seed(conn, "test-only-password-not-a-secret")
        conn.execute(text(
            "INSERT INTO sessions (user_id, token_hash, csrf_token, expires_at)"
            " SELECT id, 'h-' || email, 'c', now() + interval '1 hour' FROM users"))
    yield {"owner": owner, "app": app, "ids": ids, "settings": settings}
    app.dispose()
    owner.dispose()
    admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{DATABASE}" WITH (FORCE)'))
    admin.dispose()


def test_upgrade_from_0009_keeps_identity_data_and_downgrade_restores_the_schema(db):
    owner, settings = db["owner"], db["settings"]
    at_0009 = _snapshot(owner)
    assert at_0009["revision"] == "0009" and len(at_0009["memberships"]) == 4

    upgrade(settings, DATABASE, "head")
    at_head = _snapshot(owner)
    assert at_head["revision"] == HEAD
    for table in _OLD:  # every existing row, every existing column
        assert at_head[table] == at_0009[table], table
    with owner.connect() as conn:
        # Existing memberships are active and carry no invented change record.
        assert [tuple(r) for r in conn.execute(text(
            "SELECT DISTINCT status, updated_at, updated_by FROM memberships"))] == [("active", None, None)]
        assert conn.execute(text("SELECT count(*) FROM users WHERE password_changed_at IS NOT NULL")).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM invitations")).scalar() == 0
    assert "invitations" in at_head["tables"] and "m.status = 'active'" in at_head["policy"]

    # Nothing account-related was used yet: the downgrade works and gives back
    # exactly the 0009 schema and data.
    downgrade(settings, DATABASE, "0009")
    assert _snapshot(owner) == at_0009
    upgrade(settings, DATABASE, "head")
    assert _snapshot(owner) == at_head


@pytest.mark.parametrize("blocker", ["revoked_membership", "pending_invitation", "accepted_invitation"])
def test_downgrade_is_refused_whole_once_account_records_exist(db, blocker):
    owner, app, ids, settings = db["owner"], db["app"], db["ids"], db["settings"]
    upgrade(settings, DATABASE, "head")
    org, alice = ids["orgs"]["aurora-studio"], ids["users"]["owner@aurora.test"]
    with tenant_tx(app, user_id=alice, org_id=org) as conn:
        if blocker == "revoked_membership":
            conn.execute(text("SELECT * FROM membership_change(:u, NULL, 'revoked')"),
                         {"u": ids["users"]["viewer@aurora.test"]})
        else:
            conn.execute(text("SELECT * FROM invitation_create('new@aurora.test', 'viewer', :h, 72)"),
                         {"h": "a" * 64})
    if blocker == "accepted_invitation":
        with app.begin() as conn:
            conn.execute(text("SELECT invitation_accept_new(:h, 'New', '$argon2id$synthetic')"), {"h": "a" * 64})
    before = _snapshot(owner)

    # Also when the target is further back: the path goes through this step.
    for target in ("0009", "0008", "base"):
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState) as refusal:
            downgrade(settings, DATABASE, target)
        message = str(refusal.value)
        assert "downgrade to 0009 refused" in message and "Nothing was changed" in message
        assert _snapshot(owner) == before
    with owner.connect() as conn:  # still revoked: no access came back
        if blocker == "revoked_membership":
            assert conn.execute(text("SELECT count(*) FROM memberships WHERE status = 'revoked'")).scalar() == 1

    # Clean up for the next case (as the schema owner; tests only).
    with owner.begin() as conn:
        conn.execute(text("UPDATE memberships SET status = 'active', updated_at = NULL, updated_by = NULL"))
        conn.execute(text("DELETE FROM audit_events"))
        conn.execute(text("DELETE FROM invitations"))
        conn.execute(text("DELETE FROM memberships WHERE user_id IN (SELECT id FROM users WHERE email = 'new@aurora.test')"))
        conn.execute(text("DELETE FROM users WHERE email = 'new@aurora.test'"))
    downgrade(settings, DATABASE, "0009")
    assert _snapshot(owner)["revision"] == "0009"
