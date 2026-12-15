"""Migration 0016 (client connection links and the historical import: three
tenant tables, three lookup functions, one column and the sixth job kind) on
a database that already holds rows at 0015, its grants and row-level
security, and its downgrade policy (ADR-021): refused, changing nothing,
while any of its rows exists. Own disposable databases."""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from glowlabs.db.migrate import downgrade, upgrade
from glowlabs.db.provision import provision
from glowlabs.seed import seed

DATABASE = "glowlabs_test_upgrade_0015"
EMPTY = "glowlabs_test_empty_0016"
NEW_TABLES = {"instagram_invitations", "instagram_invitation_states", "instagram_imports"}
FUNCTIONS = ("instagram_invitation_find(text)", "instagram_client_state_find(text)",
             "instagram_client_result_find(text)")
KIND_0015 = ("CHECK ((kind = ANY (ARRAY['brand_snapshot'::text, 'structured_summary'::text,"
             " 'evidence_brief'::text, 'conversation_flow'::text, 'instagram_sync'::text])))")
KIND_0016 = ("CHECK ((kind = ANY (ARRAY['brand_snapshot'::text, 'structured_summary'::text,"
             " 'evidence_brief'::text, 'conversation_flow'::text, 'instagram_sync'::text,"
             " 'instagram_history'::text])))")


def _drop(settings, name: str) -> None:
    admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def _state(engine) -> dict:
    with engine.connect() as conn:
        return {
            "revision": conn.execute(text("SELECT version_num FROM alembic_version")).scalar(),
            "tables": sorted(conn.execute(text(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars()),
            "kind_check": conn.execute(text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'jobs_kind_check'")).scalar(),
            "connection_columns": [tuple(r) for r in conn.execute(text(
                "SELECT column_name, data_type, is_nullable FROM information_schema.columns"
                " WHERE table_name = 'instagram_connections' ORDER BY column_name"))],
            "functions": sorted(conn.execute(text(
                "SELECT proname FROM pg_proc WHERE proname LIKE 'instagram_%'")).scalars()),
            "jobs": list(conn.execute(text("SELECT (to_jsonb(j))::text FROM jobs j ORDER BY id")).scalars()),
            "connections": list(conn.execute(text(
                "SELECT (to_jsonb(c) - 'connected_via_invitation')::text FROM instagram_connections c"
                " ORDER BY id")).scalars()),
        }


def _insert_job(conn, ids, *, kind, key, status="succeeded"):
    return conn.execute(text(
        "INSERT INTO jobs (organization_id, brand_id, kind, schema_version, status, idempotency_key,"
        " request_hash, created_by) VALUES (:o, :b, :k, 'v', :s, :key, 'h', :u) RETURNING id"),
        {"o": ids["orgs"]["aurora-studio"], "b": ids["brands"]["cafe-lumen"], "k": kind, "s": status,
         "key": key, "u": ids["users"]["owner@aurora.test"]}).scalar_one()


def _insert_connection(conn, ids, *, brand="cafe-lumen", org="aurora-studio"):
    return conn.execute(text(
        "INSERT INTO instagram_connections (organization_id, brand_id, status, source, ig_user_id, username,"
        " token_ciphertext) VALUES (:o, :b, 'connected', 'mock', '1784', 'cafe', '\\x01'::bytea) RETURNING id"),
        {"o": ids["orgs"][org], "b": ids["brands"][brand]}).scalar_one()


def _insert_invitation(conn, ids, *, digest="a" * 64, lifetime="3 days"):
    return conn.execute(text(
        "INSERT INTO instagram_invitations (organization_id, brand_id, token_digest, created_by, expires_at)"
        f" VALUES (:o, :b, :d, :u, now() + interval '{lifetime}') RETURNING id"),
        {"o": ids["orgs"]["aurora-studio"], "b": ids["brands"]["cafe-lumen"], "d": digest,
         "u": ids["users"]["owner@aurora.test"]}).scalar_one()


def _insert_state(conn, ids, invitation_id, *, digest="b" * 64, lifetime="10 minutes"):
    conn.execute(text(
        "INSERT INTO instagram_invitation_states (organization_id, invitation_id, state_digest,"
        f" browser_digest, expires_at) VALUES (:o, :i, :d, :bd, now() + interval '{lifetime}')"),
        {"o": ids["orgs"]["aurora-studio"], "i": invitation_id, "d": digest, "bd": "c" * 64})


def _insert_import(conn, ids, connection_id, *, status="queued"):
    return conn.execute(text(
        "INSERT INTO instagram_imports (organization_id, brand_id, connection_id, status, item_limit,"
        " page_size) VALUES (:o, :b, :c, :s, 100, 25) RETURNING id"),
        {"o": ids["orgs"]["aurora-studio"], "b": ids["brands"]["cafe-lumen"], "c": connection_id,
         "s": status}).scalar_one()


def _clean(owner) -> None:
    with owner.begin() as conn:
        conn.execute(text("DELETE FROM instagram_imports"))
        conn.execute(text("DELETE FROM instagram_invitation_states"))
        conn.execute(text("DELETE FROM instagram_invitations"))
        conn.execute(text("DELETE FROM instagram_connections WHERE connected_via_invitation IS NOT NULL"))
        conn.execute(text("DELETE FROM jobs WHERE kind = 'instagram_history'"))


@pytest.fixture(scope="module")
def db(settings):
    provision(settings, DATABASE, drop=True)
    owner = create_engine(settings.db_url("migrator", DATABASE))
    upgrade(settings, DATABASE, "0015")
    with owner.begin() as conn:
        ids = seed(conn, "test-only-password-not-a-secret")
        _insert_job(conn, ids, kind="brand_snapshot", key="old-key-0001")
        _insert_job(conn, ids, kind="instagram_sync", key="old-key-0002")
        _insert_connection(conn, ids)
    yield {"owner": owner, "ids": ids, "settings": settings, "at_0015": _state(owner)}
    owner.dispose()
    _drop(settings, DATABASE)


def test_upgrade_from_0015_keeps_every_row_and_adds_the_tables(db):
    owner, ids, settings, at_0015 = db["owner"], db["ids"], db["settings"], db["at_0015"]
    assert at_0015["revision"] == "0015" and at_0015["kind_check"] == KIND_0015
    upgrade(settings, DATABASE, "0016")
    at_0016 = _state(owner)
    assert at_0016["revision"] == "0016" and at_0016["kind_check"] == KIND_0016
    assert at_0016["jobs"] == at_0015["jobs"]
    assert set(at_0016["tables"]) - set(at_0015["tables"]) == NEW_TABLES
    assert {c[0] for c in at_0016["connection_columns"]} - {c[0] for c in at_0015["connection_columns"]} \
        == {"connected_via_invitation"}
    # The existing connection is unchanged apart from the new, empty column.
    assert at_0016["connections"] == at_0015["connections"]
    with owner.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM instagram_connections"
                                 " WHERE connected_via_invitation IS NULL")).scalar() == 1
    with owner.connect() as conn:
        rls = dict(conn.execute(text(
            "SELECT relname, relrowsecurity FROM pg_class WHERE relname = ANY(:n)"),
            {"n": sorted(NEW_TABLES)}).all())
    assert rls == {name: True for name in NEW_TABLES}
    with owner.begin() as conn:
        _insert_job(conn, ids, kind="instagram_history", key="hist-key-0001")
        conn.execute(text("DELETE FROM jobs WHERE idempotency_key = 'hist-key-0001'"))
    with pytest.raises(IntegrityError, match="jobs_kind_check"), owner.begin() as conn:
        _insert_job(conn, ids, kind="instagram_history ", key="bad-key-0001")


def test_grants_keep_the_token_unreadable_and_invitations_away_from_the_worker(db):
    upgrade(db["settings"], DATABASE, "0016")
    with db["owner"].connect() as conn:
        def can(sql: str) -> bool:
            return conn.execute(text(f"SELECT {sql}")).scalar()

        assert not can("has_column_privilege('glowlabs_app', 'instagram_connections', 'token_ciphertext', 'SELECT')")
        assert can("has_column_privilege('glowlabs_app', 'instagram_connections', 'connected_via_invitation',"
                   " 'SELECT')")
        for table in ("instagram_invitations", "instagram_invitation_states"):
            for privilege in ("SELECT", "INSERT", "UPDATE"):
                assert not can(f"has_table_privilege('glowlabs_worker', '{table}', '{privilege}')"), table
                assert can(f"has_table_privilege('glowlabs_app', '{table}', '{privilege}')"), table
            assert not can(f"has_table_privilege('glowlabs_app', '{table}', 'DELETE')"), table
        assert can("has_table_privilege('glowlabs_worker', 'instagram_imports', 'UPDATE')")
        assert not can("has_table_privilege('glowlabs_worker', 'instagram_imports', 'INSERT')")
        assert not can("has_table_privilege('glowlabs_worker', 'instagram_imports', 'DELETE')")
        assert can("has_table_privilege('glowlabs_app', 'instagram_imports', 'DELETE')")
        for function in FUNCTIONS:
            assert can(f"has_function_privilege('glowlabs_app', '{function}', 'EXECUTE')"), function
            assert not can(f"has_function_privilege('glowlabs_worker', '{function}', 'EXECUTE')"), function
            assert not can(f"has_function_privilege('public', '{function}', 'EXECUTE')"), function


def test_constraints_bound_links_states_and_imports(db):
    owner, ids = db["owner"], db["ids"]
    upgrade(db["settings"], DATABASE, "0016")
    try:
        with owner.begin() as conn:
            invitation = _insert_invitation(conn, ids, lifetime="30 days")  # the edge is allowed
            _insert_state(conn, ids, invitation, lifetime="15 minutes")
        with pytest.raises(IntegrityError, match="bounded"), owner.begin() as conn:
            _insert_invitation(conn, ids, digest="d" * 64, lifetime="31 days")
        with pytest.raises(IntegrityError, match="short_lived"), owner.begin() as conn:
            _insert_state(conn, ids, invitation, digest="e" * 64, lifetime="16 minutes")
        with pytest.raises(IntegrityError, match="token_digest"), owner.begin() as conn:
            _insert_invitation(conn, ids)  # same digest
        with pytest.raises(IntegrityError, match="used_or_revoked"), owner.begin() as conn:
            conn.execute(text("UPDATE instagram_invitations SET used_at = now(), revoked_at = now()"))
        with owner.connect() as conn:
            connection_id = conn.execute(text("SELECT id FROM instagram_connections")).scalar()
        with owner.begin() as conn:
            _insert_import(conn, ids, connection_id)
        with pytest.raises(IntegrityError, match="one_active"), owner.begin() as conn:
            _insert_import(conn, ids, connection_id, status="running")
        with owner.begin() as conn:
            _insert_import(conn, ids, connection_id, status="completed")  # not active: allowed
        with pytest.raises(IntegrityError, match="exhausted_has_no_cursor"), owner.begin() as conn:
            conn.execute(text("UPDATE instagram_imports SET exhausted = true, next_cursor = 'c'"))
    finally:
        _clean(owner)


@pytest.mark.parametrize("blocker", ["invitation", "state", "import", "job", "connection"])
def test_downgrade_is_refused_whole_while_a_row_exists(blocker, db):
    owner, ids, settings = db["owner"], db["ids"], db["settings"]
    upgrade(settings, DATABASE, "0016")
    with owner.begin() as conn:
        if blocker in ("invitation", "state", "connection"):
            invitation = _insert_invitation(conn, ids)
            if blocker == "state":
                _insert_state(conn, ids, invitation)
            if blocker == "connection":
                conn.execute(text("DELETE FROM instagram_invitations"))
                conn.execute(text("UPDATE instagram_connections SET connected_via_invitation = :i"),
                             {"i": invitation})
        elif blocker == "import":
            _insert_import(conn, ids, conn.execute(text("SELECT id FROM instagram_connections")).scalar())
        else:
            _insert_job(conn, ids, kind="instagram_history", key="blocker-k-0001")
    before = _state(owner)
    try:
        for target in ("0015", "base"):
            with pytest.raises(Exception, match="downgrade to 0015 refused") as refusal:
                downgrade(settings, DATABASE, target)
            assert "Restore a backup" in str(refusal.value)
            assert _state(owner) == before
    finally:
        with owner.begin() as conn:  # the connection itself predates 0016: it stays
            conn.execute(text("UPDATE instagram_connections SET connected_via_invitation = NULL"))
        _clean(owner)


def test_downgrade_without_rows_restores_0015_exactly(db):
    owner, settings, at_0015 = db["owner"], db["settings"], db["at_0015"]
    upgrade(settings, DATABASE, "0016")
    downgrade(settings, DATABASE, "0015")
    restored = _state(owner)
    assert restored == at_0015
    assert not NEW_TABLES & set(restored["tables"]) and restored["functions"] == []
    upgrade(settings, DATABASE, "0016")
    downgrade(settings, DATABASE, "0015")
    assert _state(owner) == restored


def test_an_empty_database_migrates_to_head(settings):
    provision(settings, EMPTY, drop=True)
    engine = create_engine(settings.db_url("migrator", EMPTY))
    try:
        upgrade(settings, EMPTY, "0016")  # head moved on (0017 has its own tests)
        state = _state(engine)
        assert state["revision"] == "0016" and state["kind_check"] == KIND_0016 and state["jobs"] == []
        assert NEW_TABLES <= set(state["tables"])
        assert state["functions"] == sorted(f.split("(")[0] for f in FUNCTIONS)
    finally:
        engine.dispose()
        _drop(settings, EMPTY)
