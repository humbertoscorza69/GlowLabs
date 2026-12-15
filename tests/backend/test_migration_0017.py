"""Migration 0017 (pending connection replacements, the function that applies
one, the import checkpoint columns and the per-link start index) on a
database that already holds rows at 0016; its grants and row-level
security; its downgrade policy (ADR-021): refused, changing nothing, while a
pending replacement exists. Own disposable databases."""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from glowlabs.db.migrate import downgrade, upgrade
from glowlabs.db.provision import provision
from glowlabs.seed import seed
from test_migration_0016 import _drop, _insert_connection, _insert_import, _insert_invitation

DATABASE = "glowlabs_test_upgrade_0016"
EMPTY = "glowlabs_test_empty_0017"
TABLE = "instagram_pending_replacements"
FUNCTION = "instagram_replacement_apply(uuid, uuid, uuid)"


def _state(engine) -> dict:
    with engine.connect() as conn:
        return {
            "revision": conn.execute(text("SELECT version_num FROM alembic_version")).scalar(),
            "tables": sorted(conn.execute(text(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars()),
            "import_columns": sorted(conn.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'instagram_imports'"
            )).scalars()),
            "indexes": sorted(conn.execute(text(
                "SELECT indexname FROM pg_indexes WHERE tablename = 'instagram_invitation_states'")).scalars()),
            "functions": sorted(conn.execute(text(
                "SELECT proname FROM pg_proc WHERE proname LIKE 'instagram_%'")).scalars()),
            "imports": list(conn.execute(text(
                "SELECT (to_jsonb(i) - 'checkpoint_at' - 'checkpoint_skipped')::text FROM instagram_imports i"
                " ORDER BY id")).scalars()),
            "connections": list(conn.execute(text(
                "SELECT to_jsonb(c)::text FROM instagram_connections c ORDER BY id")).scalars()),
        }


def _insert_pending(conn, ids, connection_id, invitation_id, *, lifetime="72 hours", accounts=1):
    single = accounts == 1
    conn.execute(text(
        "INSERT INTO instagram_pending_replacements (organization_id, brand_id, connection_id, invitation_id,"
        " source, ig_user_id, username, candidates, token_ciphertext, base_status, base_ig_user_id,"
        f" expires_at) VALUES (:o, :b, :c, :i, 'mock', :ig, :u, CAST(:cand AS jsonb), '\\x02'::bytea,"
        f" 'connected', '1784', now() + interval '{lifetime}')"),
        {"o": ids["orgs"]["aurora-studio"], "b": ids["brands"]["cafe-lumen"], "c": connection_id,
         "i": invitation_id, "ig": "1785" if single else None, "u": "other" if single else None,
         "cand": "[]" if single else '[{"id": "1", "username": "a"}, {"id": "2", "username": "b"}]'})


@pytest.fixture(scope="module")
def db(settings):
    provision(settings, DATABASE, drop=True)
    owner = create_engine(settings.db_url("migrator", DATABASE))
    upgrade(settings, DATABASE, "0016")
    with owner.begin() as conn:
        ids = seed(conn, "test-only-password-not-a-secret")
        connection_id = _insert_connection(conn, ids)
        _insert_import(conn, ids, connection_id, status="completed")
    yield {"owner": owner, "ids": ids, "settings": settings, "connection": connection_id,
           "at_0016": _state(owner)}
    owner.dispose()
    _drop(settings, DATABASE)


def _clean(owner) -> None:
    with owner.begin() as conn:
        conn.execute(text(f"DELETE FROM {TABLE}"))
        conn.execute(text("DELETE FROM instagram_invitations"))


def test_upgrade_from_0016_keeps_every_row(db):
    owner, settings, at_0016 = db["owner"], db["settings"], db["at_0016"]
    upgrade(settings, DATABASE, "0017")
    now = _state(owner)
    assert now["revision"] == "0017"
    assert set(now["tables"]) - set(at_0016["tables"]) == {TABLE}
    assert set(now["import_columns"]) - set(at_0016["import_columns"]) == {"checkpoint_at", "checkpoint_skipped"}
    assert now["imports"] == at_0016["imports"] and now["connections"] == at_0016["connections"]
    assert "instagram_invitation_states_invitation_idx" in now["indexes"]
    with owner.connect() as conn:
        assert conn.execute(text("SELECT relrowsecurity FROM pg_class WHERE relname = :t"), {"t": TABLE}).scalar()
        assert conn.execute(text("SELECT checkpoint_skipped FROM instagram_imports")).scalar() == 0


def test_grants_keep_the_token_unreadable_and_away_from_the_worker(db):
    upgrade(db["settings"], DATABASE, "0017")
    with db["owner"].connect() as conn:
        def can(sql: str) -> bool:
            return conn.execute(text(f"SELECT {sql}")).scalar()

        assert not can(f"has_column_privilege('glowlabs_app', '{TABLE}', 'token_ciphertext', 'SELECT')")
        assert can(f"has_column_privilege('glowlabs_app', '{TABLE}', 'expires_at', 'SELECT')")
        for privilege in ("INSERT", "DELETE"):
            assert can(f"has_table_privilege('glowlabs_app', '{TABLE}', '{privilege}')")
        assert not can(f"has_table_privilege('glowlabs_app', '{TABLE}', 'UPDATE')")
        for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            assert not can(f"has_table_privilege('glowlabs_worker', '{TABLE}', '{privilege}')")
        assert can(f"has_function_privilege('glowlabs_app', '{FUNCTION}', 'EXECUTE')")
        assert not can(f"has_function_privilege('glowlabs_worker', '{FUNCTION}', 'EXECUTE')")
        assert not can(f"has_function_privilege('public', '{FUNCTION}', 'EXECUTE')")
        definer, config = conn.execute(text(
            "SELECT prosecdef, proconfig FROM pg_proc WHERE proname = 'instagram_replacement_apply'")).one()
        assert definer is True and config == ["search_path=public, pg_temp"]


def test_constraints(db):
    owner, ids = db["owner"], db["ids"]
    upgrade(db["settings"], DATABASE, "0017")
    try:
        with owner.begin() as conn:
            invitation = _insert_invitation(conn, ids, digest="f" * 64)
            _insert_pending(conn, ids, db["connection"], invitation, lifetime="30 days")
        with pytest.raises(IntegrityError, match="organization_id_brand_id"), owner.begin() as conn:
            _insert_pending(conn, ids, db["connection"], invitation)  # one per brand
        _clean(owner)
        with owner.begin() as conn:
            invitation = _insert_invitation(conn, ids, digest="f" * 64)
        with pytest.raises(IntegrityError, match="bounded"), owner.begin() as conn:
            _insert_pending(conn, ids, db["connection"], invitation, lifetime="31 days")
        with owner.begin() as conn:
            _insert_pending(conn, ids, db["connection"], invitation, accounts=2)
        with pytest.raises(IntegrityError, match="pending_replacements_account"), owner.begin() as conn:
            conn.execute(text(f"UPDATE {TABLE} SET candidates = '[]'"))
        with pytest.raises(IntegrityError, match="checkpoint_skipped"), owner.begin() as conn:
            conn.execute(text("UPDATE instagram_imports SET checkpoint_skipped = -1"))
    finally:
        _clean(owner)


def test_downgrade_is_refused_while_a_replacement_waits(db):
    owner, ids, settings = db["owner"], db["ids"], db["settings"]
    upgrade(settings, DATABASE, "0017")
    with owner.begin() as conn:
        _insert_pending(conn, ids, db["connection"], _insert_invitation(conn, ids, digest="e" * 64))
    before = _state(owner)
    try:
        with pytest.raises(Exception, match="downgrade to 0016 refused") as refusal:
            downgrade(settings, DATABASE, "0016")
        assert "Approve or reject" in str(refusal.value)
        assert _state(owner) == before
    finally:
        _clean(owner)


def test_downgrade_without_replacements_restores_0016(db):
    owner, settings, at_0016 = db["owner"], db["settings"], db["at_0016"]
    upgrade(settings, DATABASE, "0017")
    with owner.begin() as conn:
        conn.execute(text("UPDATE instagram_imports SET checkpoint_at = now(), checkpoint_skipped = 2"))
    downgrade(settings, DATABASE, "0016")
    assert _state(owner) == at_0016
    upgrade(settings, DATABASE, "0017")
    downgrade(settings, DATABASE, "0016")
    assert _state(owner) == at_0016


def test_an_empty_database_migrates_to_head(settings):
    provision(settings, EMPTY, drop=True)
    engine = create_engine(settings.db_url("migrator", EMPTY))
    try:
        upgrade(settings, EMPTY, "head")
        state = _state(engine)
        assert state["revision"] == "0017" and TABLE in state["tables"]
        assert "instagram_replacement_apply" in state["functions"]
    finally:
        engine.dispose()
        _drop(settings, EMPTY)
