"""Migration 0015 (read-only Instagram connection: three tenant tables and the
fifth job kind) on a database that already holds jobs at 0014, on an empty
database, its CHECK constraints, and its downgrade policy (ADR-021): refused,
changing nothing, while any connection, state, media or instagram_sync job
exists. Own disposable databases."""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from glowlabs.db.migrate import downgrade, upgrade
from glowlabs.db.provision import provision
from glowlabs.seed import seed

DATABASE = "glowlabs_test_upgrade_0014"
EMPTY = "glowlabs_test_empty_0015"
NEW_TABLES = {"meta_oauth_states", "instagram_connections", "instagram_media"}
KIND_0014 = ("CHECK ((kind = ANY (ARRAY['brand_snapshot'::text, 'structured_summary'::text,"
             " 'evidence_brief'::text, 'conversation_flow'::text])))")
KIND_0015 = ("CHECK ((kind = ANY (ARRAY['brand_snapshot'::text, 'structured_summary'::text,"
             " 'evidence_brief'::text, 'conversation_flow'::text, 'instagram_sync'::text])))")
DIGEST = "a" * 64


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
            "constraints": [tuple(r) for r in conn.execute(text(
                "SELECT conname, contype, pg_get_constraintdef(oid) FROM pg_constraint"
                " WHERE conrelid = 'jobs'::regclass ORDER BY conname"))],
            "columns": [tuple(r) for r in conn.execute(text(
                "SELECT column_name, data_type, is_nullable, column_default FROM information_schema.columns"
                " WHERE table_schema = 'public' AND table_name = 'jobs' ORDER BY column_name"))],
            "indexes": [tuple(r) for r in conn.execute(text(
                "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'jobs'"
                " ORDER BY indexname"))],
            "jobs": list(conn.execute(text("SELECT (to_jsonb(j))::text FROM jobs j ORDER BY id")).scalars()),
        }


def _kind_check(state: dict) -> str:
    return dict((c[0], c[2]) for c in state["constraints"])["jobs_kind_check"]


def _insert_job(conn, ids, *, kind, key, status="queued"):
    return conn.execute(text(
        "INSERT INTO jobs (organization_id, brand_id, kind, schema_version, status, idempotency_key,"
        " request_hash, created_by) VALUES (:o, :b, :k, 'v', :s, :key, 'h', :u) RETURNING id"),
        {"o": ids["orgs"]["aurora-studio"], "b": ids["brands"]["cafe-lumen"], "k": kind, "s": status,
         "key": key, "u": ids["users"]["owner@aurora.test"]}).scalar_one()


def _insert_connection(conn, ids, *, status="connected", token=b"\x01tok", ig="1784", username="cafe",
                       org="aurora-studio", brand="cafe-lumen"):
    return conn.execute(text(
        "INSERT INTO instagram_connections (organization_id, brand_id, status, source, ig_user_id, username,"
        " token_ciphertext) VALUES (:o, :b, :s, 'mock', :ig, :un, :t) RETURNING id"),
        {"o": ids["orgs"][org], "b": ids["brands"][brand], "s": status, "ig": ig, "un": username,
         "t": token}).scalar_one()


def _insert_state(conn, ids, *, digest=DIGEST, lifetime="10 minutes"):
    conn.execute(text(
        "INSERT INTO meta_oauth_states (organization_id, brand_id, user_id, state_digest, expires_at)"
        f" VALUES (:o, :b, :u, :d, now() + interval '{lifetime}')"),
        {"o": ids["orgs"]["aurora-studio"], "b": ids["brands"]["cafe-lumen"],
         "u": ids["users"]["owner@aurora.test"], "d": digest})


def _rls(engine) -> dict:
    with engine.connect() as conn:
        return dict(conn.execute(text(
            "SELECT relname, relrowsecurity FROM pg_class WHERE relnamespace = 'public'::regnamespace"
            " AND relname = ANY(:names)"), {"names": sorted(NEW_TABLES)}).all())


def _clean(owner) -> None:
    with owner.begin() as conn:
        conn.execute(text("DELETE FROM instagram_media"))
        conn.execute(text("DELETE FROM instagram_connections"))
        conn.execute(text("DELETE FROM meta_oauth_states"))
        conn.execute(text("DELETE FROM jobs WHERE kind = 'instagram_sync'"))


@pytest.fixture(scope="module")
def db(settings):
    provision(settings, DATABASE, drop=True)
    owner = create_engine(settings.db_url("migrator", DATABASE))
    upgrade(settings, DATABASE, "0014")
    with owner.begin() as conn:
        ids = seed(conn, "test-only-password-not-a-secret")
        _insert_job(conn, ids, kind="brand_snapshot", key="old-key-0001", status="succeeded")
        _insert_job(conn, ids, kind="structured_summary", key="old-key-0002", status="failed")
        _insert_job(conn, ids, kind="evidence_brief", key="old-key-0003", status="succeeded")
        _insert_job(conn, ids, kind="conversation_flow", key="old-key-0004", status="succeeded")
    yield {"owner": owner, "ids": ids, "settings": settings, "at_0014": _state(owner)}
    owner.dispose()
    _drop(settings, DATABASE)


def test_upgrade_from_0014_keeps_every_row_and_adds_the_tables(db):
    owner, ids, settings, at_0014 = db["owner"], db["ids"], db["settings"], db["at_0014"]
    assert at_0014["revision"] == "0014" and len(at_0014["jobs"]) == 4
    assert _kind_check(at_0014) == KIND_0014 and not NEW_TABLES & set(at_0014["tables"])

    upgrade(settings, DATABASE, "0015")
    at_0015 = _state(owner)
    assert at_0015["revision"] == "0015"
    assert at_0015["jobs"] == at_0014["jobs"]  # every row unchanged
    assert at_0015["columns"] == at_0014["columns"] and at_0015["indexes"] == at_0014["indexes"]
    assert _kind_check(at_0015) == KIND_0015
    assert [c for c in at_0015["constraints"] if c[0] != "jobs_kind_check"] == [
        c for c in at_0014["constraints"] if c[0] != "jobs_kind_check"]
    assert set(at_0015["tables"]) - set(at_0014["tables"]) == NEW_TABLES
    assert _rls(owner) == {name: True for name in NEW_TABLES}

    with owner.begin() as conn:
        _insert_job(conn, ids, kind="instagram_sync", key="ig-key-0001")
        conn.execute(text("DELETE FROM jobs WHERE idempotency_key = 'ig-key-0001'"))
    for bad in ("run_shell", "instagram_sync ", "INSTAGRAM_SYNC", ""):
        with pytest.raises(IntegrityError, match="jobs_kind_check"):
            with owner.begin() as conn:
                _insert_job(conn, ids, kind=bad, key="bad-key-0001")


def test_a_connection_holds_a_token_exactly_while_it_can_use_it(db):
    owner, ids = db["owner"], db["ids"]
    upgrade(db["settings"], DATABASE, "0015")
    try:
        with owner.begin() as conn:  # the valid combinations
            _insert_connection(conn, ids)  # connected, with token
            _insert_connection(conn, ids, status="needs_account_choice", ig=None, username=None,
                               org="boreal-media", brand="fjord-outdoor")
        _clean(owner)
        for label, change in (
            ("connected without a token", {"token": None}),
            ("needs choice without a token", {"status": "needs_account_choice", "token": None,
                                              "ig": None, "username": None}),
            ("disconnected with a token", {"status": "disconnected"}),
            ("reauthorization with a token", {"status": "reauthorization_required"}),
        ):
            with pytest.raises(IntegrityError, match="token_iff_usable"), owner.begin() as conn:
                _insert_connection(conn, ids, **change)
                pytest.fail(f"{label}: accepted")
        for status in ("disconnected", "reauthorization_required"):  # no token is the valid form
            with owner.begin() as conn:
                _insert_connection(conn, ids, status=status, token=None)
            _clean(owner)
        with pytest.raises(IntegrityError, match="status"), owner.begin() as conn:
            _insert_connection(conn, ids, status="paused")
    finally:
        _clean(owner)


def test_a_connected_row_needs_its_account_and_a_brand_has_one_connection(db):
    owner, ids = db["owner"], db["ids"]
    upgrade(db["settings"], DATABASE, "0015")
    try:
        for change in ({"ig": None}, {"username": None}):
            with pytest.raises(IntegrityError, match="account_when_connected"), owner.begin() as conn:
                _insert_connection(conn, ids, **change)
        with owner.begin() as conn:
            _insert_connection(conn, ids)
        with pytest.raises(IntegrityError, match="instagram_connections_organization_id_brand_id_key"):
            with owner.begin() as conn:
                _insert_connection(conn, ids)
        with pytest.raises(IntegrityError):  # a brand of another organization is a foreign-key error
            with owner.begin() as conn:
                conn.execute(text(
                    "INSERT INTO instagram_connections (organization_id, brand_id, status, source)"
                    " VALUES (:o, :b, 'disconnected', 'mock')"),
                    {"o": ids["orgs"]["aurora-studio"], "b": ids["brands"]["fjord-outdoor"]})
    finally:
        _clean(owner)


def test_a_state_is_short_lived_and_unique(db):
    owner, ids = db["owner"], db["ids"]
    upgrade(db["settings"], DATABASE, "0015")
    try:
        with owner.begin() as conn:
            _insert_state(conn, ids)
            _insert_state(conn, ids, digest="b" * 64, lifetime="15 minutes")  # the edge is allowed
        with pytest.raises(IntegrityError, match="short_lived"), owner.begin() as conn:
            _insert_state(conn, ids, digest="c" * 64, lifetime="16 minutes")
        with pytest.raises(IntegrityError, match="state_digest"), owner.begin() as conn:
            _insert_state(conn, ids)  # same digest
        with pytest.raises(IntegrityError, match="state_digest"), owner.begin() as conn:
            _insert_state(conn, ids, digest="short")
    finally:
        _clean(owner)


def test_downgrade_without_rows_restores_0014_exactly(db):
    owner, settings, at_0014 = db["owner"], db["settings"], db["at_0014"]
    upgrade(settings, DATABASE, "0015")
    downgrade(settings, DATABASE, "0014")
    restored = _state(owner)
    assert restored == at_0014  # tables, constraint text, columns, indexes, rows
    assert _kind_check(restored) == KIND_0014 and not NEW_TABLES & set(restored["tables"])
    with pytest.raises(IntegrityError, match="jobs_kind_check"):
        with owner.begin() as conn:
            _insert_job(conn, db["ids"], kind="instagram_sync", key="ig-key-0002")
    upgrade(settings, DATABASE, "0015")
    assert _state(owner)["revision"] == "0015"
    downgrade(settings, DATABASE, "0014")
    assert _state(owner) == restored  # a second round trip changes nothing


@pytest.mark.parametrize("blocker", ["connection", "state", "job"])
def test_downgrade_is_refused_whole_while_an_instagram_row_exists(blocker, db):
    owner, ids, settings = db["owner"], db["ids"], db["settings"]
    upgrade(settings, DATABASE, "0015")
    with owner.begin() as conn:
        if blocker == "connection":
            _insert_connection(conn, ids)
        elif blocker == "state":
            _insert_state(conn, ids)
        else:
            _insert_job(conn, ids, kind="instagram_sync", key="blocker-k-0001")
    before = _state(owner)
    try:
        for target in ("0014", "0013", "base"):  # also further back: the path goes through this step
            with pytest.raises(Exception, match="downgrade to 0014 refused") as refusal:
                downgrade(settings, DATABASE, target)
            assert "Restore a backup" in str(refusal.value)
            assert _state(owner) == before
        assert before["revision"] == "0015" and _kind_check(before) == KIND_0015
        assert NEW_TABLES <= set(before["tables"])
        with owner.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM instagram_connections")).scalar() == (
                1 if blocker == "connection" else 0)
    finally:
        _clean(owner)  # schema owner, tests only: the way back is open again
    downgrade(settings, DATABASE, "0014")
    assert _state(owner)["revision"] == "0014"


def test_an_empty_database_migrates_to_head(settings):
    provision(settings, EMPTY, drop=True)
    engine = create_engine(settings.db_url("migrator", EMPTY))
    try:
        upgrade(settings, EMPTY, "0015")  # head moved on (0016 has its own tests)
        state = _state(engine)
        assert state["revision"] == "0015" and _kind_check(state) == KIND_0015 and state["jobs"] == []
        assert NEW_TABLES <= set(state["tables"]) and _rls(engine) == {name: True for name in NEW_TABLES}
    finally:
        engine.dispose()
        _drop(settings, EMPTY)
