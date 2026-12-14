"""Migration 0014 (conversation flow: four tenant tables and the fourth job
kind) on a database that already holds jobs at 0013, on an empty database,
its CHECK constraints, and its downgrade policy (ADR-021): refused, changing
nothing, while any conversation row or job exists. Own disposable databases."""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from glowlabs.db.migrate import downgrade, upgrade
from glowlabs.db.provision import provision
from glowlabs.seed import seed

DATABASE = "glowlabs_test_upgrade_0013"
EMPTY = "glowlabs_test_empty_0014"
NEW_TABLES = {"conversation_events", "contacts", "reply_intents", "handoffs"}
KIND_0013 = "CHECK ((kind = ANY (ARRAY['brand_snapshot'::text, 'structured_summary'::text, 'evidence_brief'::text])))"
KIND_0014 = ("CHECK ((kind = ANY (ARRAY['brand_snapshot'::text, 'structured_summary'::text,"
             " 'evidence_brief'::text, 'conversation_flow'::text])))")
OK_POLICY = '{"allowed": true, "reason": null}'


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


def _insert_event(conn, ids, *, key="evt-1", source="synthetic", job_id=None):
    return conn.execute(text(
        "INSERT INTO conversation_events (organization_id, brand_id, platform, kind, source,"
        " external_event_id, post_id, comment_id, author_id, author_username, body, eligibility,"
        " flow_name, job_id) VALUES (:o, :b, 'instagram', 'comment', :src, :key, 'p', :key, 'a', 'ana',"
        " 'price?', '{}'::jsonb, 'price_inquiry.v1', :j) RETURNING id"),
        {"o": ids["orgs"]["aurora-studio"], "b": ids["brands"]["cafe-lumen"], "src": source, "key": key,
         "j": job_id}).scalar_one()


def _insert_intent(conn, ids, event_id, job_id, *, status="simulated", transport="fake", policy=OK_POLICY,
                   node="reply"):
    conn.execute(text(
        "INSERT INTO reply_intents (organization_id, brand_id, event_id, job_id, flow_name, node_id, channel,"
        " body, status, transport, transport_ref, policy) VALUES (:o, :b, :e, :j, 'f', :n,"
        " 'instagram_private_reply', 'hi', :s, :t, 'ref', CAST(:p AS jsonb))"),
        {"o": ids["orgs"]["aurora-studio"], "b": ids["brands"]["cafe-lumen"], "e": event_id, "j": job_id,
         "n": node, "s": status, "t": transport, "p": policy})


def _rls(engine) -> dict:
    with engine.connect() as conn:
        return dict(conn.execute(text(
            "SELECT relname, relrowsecurity FROM pg_class WHERE relnamespace = 'public'::regnamespace"
            " AND relname = ANY(:names)"), {"names": sorted(NEW_TABLES)}).all())


@pytest.fixture(scope="module")
def db(settings):
    provision(settings, DATABASE, drop=True)
    owner = create_engine(settings.db_url("migrator", DATABASE))
    upgrade(settings, DATABASE, "0013")
    with owner.begin() as conn:
        ids = seed(conn, "test-only-password-not-a-secret")
        _insert_job(conn, ids, kind="brand_snapshot", key="old-key-0001", status="succeeded")
        _insert_job(conn, ids, kind="structured_summary", key="old-key-0002", status="failed")
        _insert_job(conn, ids, kind="evidence_brief", key="old-key-0003", status="succeeded")
    yield {"owner": owner, "ids": ids, "settings": settings, "at_0013": _state(owner)}
    owner.dispose()
    _drop(settings, DATABASE)


def test_upgrade_from_0013_keeps_every_row_and_adds_the_tables(db):
    owner, ids, settings, at_0013 = db["owner"], db["ids"], db["settings"], db["at_0013"]
    assert at_0013["revision"] == "0013" and len(at_0013["jobs"]) == 3
    assert _kind_check(at_0013) == KIND_0013 and not NEW_TABLES & set(at_0013["tables"])

    upgrade(settings, DATABASE, "0014")
    at_0014 = _state(owner)
    assert at_0014["revision"] == "0014"
    assert at_0014["jobs"] == at_0013["jobs"]  # every row unchanged
    assert at_0014["columns"] == at_0013["columns"] and at_0014["indexes"] == at_0013["indexes"]
    assert _kind_check(at_0014) == KIND_0014
    assert [c for c in at_0014["constraints"] if c[0] != "jobs_kind_check"] == [
        c for c in at_0013["constraints"] if c[0] != "jobs_kind_check"]
    assert set(at_0014["tables"]) - set(at_0013["tables"]) == NEW_TABLES
    assert _rls(owner) == {name: True for name in NEW_TABLES}

    with owner.begin() as conn:
        _insert_job(conn, ids, kind="conversation_flow", key="conv-key-0001")
        conn.execute(text("DELETE FROM jobs WHERE idempotency_key = 'conv-key-0001'"))
    for bad in ("run_shell", "conversation_flow ", "CONVERSATION_FLOW", ""):
        with pytest.raises(IntegrityError, match="jobs_kind_check"):
            with owner.begin() as conn:
                _insert_job(conn, ids, kind=bad, key="bad-key-0001")


def test_the_check_constraints_allow_only_the_synthetic_simulated_case(db):
    owner, ids, settings = db["owner"], db["ids"], db["settings"]
    upgrade(settings, DATABASE, "0014")

    with pytest.raises(IntegrityError, match="source"):
        with owner.begin() as conn:
            _insert_event(conn, ids, key="evt-bad", source="webhook")

    with owner.begin() as conn:  # the valid combination is accepted
        job = _insert_job(conn, ids, kind="conversation_flow", key="conv-key-0002")
        event = _insert_event(conn, ids, key="evt-ok", job_id=job)
        _insert_intent(conn, ids, event, job)
    try:
        for label, change, match in (
            ("status", {"status": "sent"}, "status"),
            ("transport", {"transport": "meta"}, "transport"),
            ("policy denied", {"policy": '{"allowed": false, "reason": "self_comment"}'}, "policy_allowed"),
            ("policy allowed is a string", {"policy": '{"allowed": "yes"}'}, "policy_allowed"),
        ):
            with pytest.raises(IntegrityError, match=match), owner.begin() as conn:
                _insert_intent(conn, ids, event, job, node=f"other-{label}", **change)
                pytest.fail(f"{label}: accepted")
        with pytest.raises(IntegrityError, match="reply_intents_organization_id_event_id_node_id_key"):
            with owner.begin() as conn:  # one intent per event and node
                _insert_intent(conn, ids, event, job)
        with owner.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM reply_intents")).scalar() == 1
    finally:
        with owner.begin() as conn:
            conn.execute(text("DELETE FROM reply_intents"))
            conn.execute(text("DELETE FROM conversation_events"))
            conn.execute(text("DELETE FROM jobs WHERE idempotency_key = 'conv-key-0002'"))


@pytest.mark.parametrize("policy", ["{}", '{"allowed": null}', '{"reason": null}'])
def test_a_policy_without_an_explicit_allowed_true_is_refused(policy, db):
    """BUG CANDIDATE (left failing on purpose): ``reply_intents_policy_allowed`` is
    ``(policy ->> 'allowed') = 'true'``, which is NULL, hence accepted by CHECK, when the key is missing."""
    owner, ids, settings = db["owner"], db["ids"], db["settings"]
    upgrade(settings, DATABASE, "0014")
    with owner.begin() as conn:
        job = _insert_job(conn, ids, kind="conversation_flow", key="conv-key-0004")
        event = _insert_event(conn, ids, key="evt-policy", job_id=job)
    try:
        with pytest.raises(IntegrityError, match="policy_allowed"), owner.begin() as conn:
            _insert_intent(conn, ids, event, job, policy=policy)
            pytest.fail("a reply intent without an allowing policy was stored")
    finally:
        with owner.begin() as conn:
            conn.execute(text("DELETE FROM reply_intents"))
            conn.execute(text("DELETE FROM conversation_events"))
            conn.execute(text("DELETE FROM jobs WHERE idempotency_key = 'conv-key-0004'"))


def test_downgrade_without_conversation_rows_restores_0013_exactly(db):
    owner, settings, at_0013 = db["owner"], db["settings"], db["at_0013"]
    upgrade(settings, DATABASE, "0014")
    downgrade(settings, DATABASE, "0013")
    restored = _state(owner)
    assert restored == at_0013  # tables, constraint text, columns, indexes, rows
    assert _kind_check(restored) == KIND_0013 and not NEW_TABLES & set(restored["tables"])
    with pytest.raises(IntegrityError, match="jobs_kind_check"):
        with owner.begin() as conn:
            _insert_job(conn, db["ids"], kind="conversation_flow", key="conv-key-0003")
    upgrade(settings, DATABASE, "0014")
    assert _state(owner)["revision"] == "0014"
    downgrade(settings, DATABASE, "0013")
    assert _state(owner) == restored  # a second round trip changes nothing


@pytest.mark.parametrize("blocker", ["event", "job"])
def test_downgrade_is_refused_whole_while_a_conversation_row_exists(blocker, db):
    owner, ids, settings = db["owner"], db["ids"], db["settings"]
    upgrade(settings, DATABASE, "0014")
    with owner.begin() as conn:
        if blocker == "event":
            _insert_event(conn, ids, key="evt-blocker")
        else:
            _insert_job(conn, ids, kind="conversation_flow", key="blocker-k-0001")
    before = _state(owner)

    for target in ("0013", "0012", "base"):  # also further back: the path goes through this step
        with pytest.raises(Exception, match="downgrade to 0013 refused") as refusal:
            downgrade(settings, DATABASE, target)
        assert "Restore a backup" in str(refusal.value)
        assert _state(owner) == before
    assert before["revision"] == "0014" and _kind_check(before) == KIND_0014
    assert NEW_TABLES <= set(before["tables"])

    with owner.begin() as conn:  # clean up (schema owner, tests only): the way back is open again
        conn.execute(text("DELETE FROM conversation_events"))
        conn.execute(text("DELETE FROM jobs WHERE kind = 'conversation_flow'"))
    downgrade(settings, DATABASE, "0013")
    assert _state(owner)["revision"] == "0013"


def test_an_empty_database_migrates_to_head(settings):
    provision(settings, EMPTY, drop=True)
    engine = create_engine(settings.db_url("migrator", EMPTY))
    try:
        upgrade(settings, EMPTY, "0014")  # head moved on (0015 has its own tests)
        state = _state(engine)
        assert state["revision"] == "0014" and _kind_check(state) == KIND_0014 and state["jobs"] == []
        assert NEW_TABLES <= set(state["tables"]) and _rls(engine) == {name: True for name in NEW_TABLES}
    finally:
        engine.dispose()
        _drop(settings, EMPTY)
