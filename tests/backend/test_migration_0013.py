"""Migration 0013 (third job kind, ``evidence_brief``) on a database that
already holds jobs at 0012, on an empty database, and its downgrade policy
(ADR-021): refused, changing nothing, while a brief job exists. Own
disposable databases."""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from glowlabs.db.migrate import downgrade, upgrade
from glowlabs.db.provision import provision
from glowlabs.seed import seed

DATABASE = "glowlabs_test_upgrade_0012"
EMPTY = "glowlabs_test_empty_0013"
KIND_0012 = "CHECK ((kind = ANY (ARRAY['brand_snapshot'::text, 'structured_summary'::text])))"
KIND_0013 = "CHECK ((kind = ANY (ARRAY['brand_snapshot'::text, 'structured_summary'::text, 'evidence_brief'::text])))"


def _drop(settings, name: str) -> None:
    admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def _state(engine) -> dict:
    with engine.connect() as conn:
        return {
            "revision": conn.execute(text("SELECT version_num FROM alembic_version")).scalar(),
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


@pytest.fixture(scope="module")
def db(settings):
    provision(settings, DATABASE, drop=True)
    owner = create_engine(settings.db_url("migrator", DATABASE))
    upgrade(settings, DATABASE, "0012")
    with owner.begin() as conn:
        ids = seed(conn, "test-only-password-not-a-secret")
        _insert_job(conn, ids, kind="brand_snapshot", key="old-key-0001", status="succeeded")
        _insert_job(conn, ids, kind="structured_summary", key="old-key-0002", status="failed")
    yield {"owner": owner, "ids": ids, "settings": settings}
    owner.dispose()
    _drop(settings, DATABASE)


def test_upgrade_from_0012_keeps_every_row_and_accepts_the_new_kind(db):
    owner, ids, settings = db["owner"], db["ids"], db["settings"]
    at_0012 = _state(owner)
    assert at_0012["revision"] == "0012" and len(at_0012["jobs"]) == 2
    assert _kind_check(at_0012) == KIND_0012

    upgrade(settings, DATABASE, "0013")
    at_0013 = _state(owner)
    assert at_0013["revision"] == "0013"
    assert at_0013["jobs"] == at_0012["jobs"]  # every row unchanged
    assert at_0013["columns"] == at_0012["columns"] and at_0013["indexes"] == at_0012["indexes"]
    assert _kind_check(at_0013) == KIND_0013
    # Only the kind constraint differs.
    assert [c for c in at_0013["constraints"] if c[0] != "jobs_kind_check"] == [
        c for c in at_0012["constraints"] if c[0] != "jobs_kind_check"]

    with owner.begin() as conn:
        _insert_job(conn, ids, kind="evidence_brief", key="brief-key-0001")
        conn.execute(text("DELETE FROM jobs WHERE idempotency_key = 'brief-key-0001'"))
    for bad in ("run_shell", "evidence_brief ", "EVIDENCE_BRIEF", ""):
        with pytest.raises(IntegrityError, match="jobs_kind_check"):
            with owner.begin() as conn:
                _insert_job(conn, ids, kind=bad, key="bad-key-0001")


def test_downgrade_without_a_brief_job_restores_0012_exactly(db):
    owner, settings = db["owner"], db["settings"]
    upgrade(settings, DATABASE, "0013")
    downgrade(settings, DATABASE, "0012")
    restored = _state(owner)
    assert restored["revision"] == "0012" and _kind_check(restored) == KIND_0012
    with pytest.raises(IntegrityError, match="jobs_kind_check"):
        with owner.begin() as conn:
            _insert_job(conn, db["ids"], kind="evidence_brief", key="brief-key-0002")
    upgrade(settings, DATABASE, "0013")
    assert _state(owner)["revision"] == "0013"
    downgrade(settings, DATABASE, "0012")
    assert _state(owner) == restored  # a second round trip changes nothing


def test_downgrade_is_refused_whole_while_a_brief_job_exists(db):
    owner, ids, settings = db["owner"], db["ids"], db["settings"]
    upgrade(settings, DATABASE, "0013")
    with owner.begin() as conn:
        _insert_job(conn, ids, kind="evidence_brief", key="blocker-k-0001")
    before = _state(owner)

    for target in ("0012", "0011", "base"):  # also further back: the path goes through this step
        with pytest.raises(Exception, match="downgrade to 0012 refused") as refusal:
            downgrade(settings, DATABASE, target)
        assert "Restore a backup" in str(refusal.value)
        assert _state(owner) == before
    assert before["revision"] == "0013" and _kind_check(before) == KIND_0013

    with owner.begin() as conn:  # clean up (schema owner, tests only): the way back is open again
        conn.execute(text("DELETE FROM jobs WHERE idempotency_key = 'blocker-k-0001'"))
    downgrade(settings, DATABASE, "0012")
    assert _state(owner)["revision"] == "0012"


def test_an_empty_database_migrates_to_head(settings):
    provision(settings, EMPTY, drop=True)
    engine = create_engine(settings.db_url("migrator", EMPTY))
    try:
        upgrade(settings, EMPTY, "0013")  # head moved on (0014 has its own tests)
        state = _state(engine)
        assert state["revision"] == "0013" and _kind_check(state) == KIND_0013 and state["jobs"] == []
    finally:
        engine.dispose()
        _drop(settings, EMPTY)
