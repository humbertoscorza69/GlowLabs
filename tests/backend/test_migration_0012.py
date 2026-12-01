"""Migration 0012 (job input, second job kind, requested model) on a database
that already holds jobs, results and usage at 0011, its constraints, and its
downgrade policy (ADR-021): refused, changing nothing, while a job of the new
kind, a non-empty input or a requested model exists. Own disposable database."""

import json

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from glowlabs.db.migrate import downgrade, upgrade
from glowlabs.db.provision import provision
from glowlabs.seed import seed
from test_migrations import HEAD

DATABASE = "glowlabs_test_upgrade_0011"
NEW_COLUMNS = {"jobs": "input", "usage_events": "requested_model"}


def _schema(engine) -> dict:
    """Everything the migration touches, as data (for exact comparisons)."""
    with engine.connect() as conn:
        out = {"revision": conn.execute(text("SELECT version_num FROM alembic_version")).scalar()}
        for table in ("jobs", "usage_events"):
            out[f"{table}.columns"] = [tuple(r) for r in conn.execute(text(
                "SELECT column_name, data_type, is_nullable, column_default FROM information_schema.columns"
                " WHERE table_schema = 'public' AND table_name = :t ORDER BY column_name"), {"t": table})]
            out[f"{table}.constraints"] = [tuple(r) for r in conn.execute(text(
                "SELECT conname, contype, pg_get_constraintdef(oid) FROM pg_constraint"
                " WHERE conrelid = CAST(:t AS regclass) ORDER BY conname"), {"t": table})]
            out[f"{table}.indexes"] = [tuple(r) for r in conn.execute(text(
                "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"
                " AND tablename = :t ORDER BY indexname"), {"t": table})]
    return out


def _rows(engine, without: bool) -> dict:
    """Every row of the three tables as jsonb text; ``without`` drops the new columns."""
    drop = {"jobs": " - 'input'", "usage_events": " - 'requested_model'", "job_results": ""}
    with engine.connect() as conn:
        return {t: list(conn.execute(text(
            f"SELECT (to_jsonb(r){drop[t] if without else ''})::text FROM {t} r ORDER BY 1")).scalars())
            for t in drop}


@pytest.fixture(scope="module")
def db(settings):
    provision(settings, DATABASE, drop=True)
    owner = create_engine(settings.db_url("migrator", DATABASE))
    upgrade(settings, DATABASE, "0011")
    with owner.begin() as conn:
        ids = seed(conn, "test-only-password-not-a-secret")
        org, brand = ids["orgs"]["aurora-studio"], ids["brands"]["cafe-lumen"]
        user = ids["users"]["owner@aurora.test"]
        for n, status in enumerate(("succeeded", "failed", "dead_letter"), start=1):
            job = conn.execute(text(
                "INSERT INTO jobs (organization_id, brand_id, kind, schema_version, status, idempotency_key,"
                " request_hash, attempt, created_by, finished_at, error)"
                " VALUES (:o, :b, 'brand_snapshot', 'brand_snapshot.v1', :s, :k, :h, 1, :u, now(),"
                " CAST(:e AS jsonb)) RETURNING id"),
                {"o": org, "b": brand, "s": status, "k": f"old-key-{n:04d}", "h": f"hash-{n}", "u": user,
                 "e": None if status == "succeeded" else json.dumps({"code": "x", "retryable": False})}).scalar_one()
            if status == "succeeded":
                conn.execute(text(
                    "INSERT INTO job_results (job_id, organization_id, schema_version, result, result_hash,"
                    " attempt, fencing_token) VALUES (:j, :o, 'brand_snapshot.v1', '{\"a\": 1}', 'rh', 1, 1)"),
                    {"j": job, "o": org})
                conn.execute(text(
                    "INSERT INTO usage_events (organization_id, job_id, attempt, kind, outcome, usage_source,"
                    " duration_ms, resources_null_reason, tokens_null_reason, cost_null_reason)"
                    " VALUES (:o, :j, 1, 'job_attempt', 'succeeded', 'worker_measured', 12, 'test',"
                    " 'no_ai_invocation', 'local_compute_not_metered')"), {"o": org, "j": job})
            elif status == "failed":  # a fully populated old-style row
                conn.execute(text(
                    "INSERT INTO usage_events (organization_id, job_id, attempt, kind, outcome, usage_source,"
                    " resources_null_reason, provider, model, input_tokens, output_tokens, cost_amount,"
                    " cost_currency, cost_kind)"
                    " VALUES (:o, :j, 1, 'job_attempt', 'failed', 'provider_reported', 'test', 'old', 'm', 3, 4,"
                    " 0.5, 'EUR', 'actual')"), {"o": org, "j": job})
            else:  # abandoned attempt written by the queue
                conn.execute(text(
                    "INSERT INTO usage_events (organization_id, job_id, attempt, kind, outcome, usage_source,"
                    " resources_null_reason, tokens_null_reason, cost_null_reason)"
                    " VALUES (:o, :j, 1, 'job_attempt', 'abandoned', 'queue_recovery', 'test',"
                    " 'unknown_attempt_abandoned', 'unknown_attempt_abandoned')"), {"o": org, "j": job})
    yield {"owner": owner, "ids": ids, "settings": settings}
    owner.dispose()
    admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{DATABASE}" WITH (FORCE)'))
    admin.dispose()


def _insert_job(conn, ids, *, kind="brand_snapshot", job_input="{}", key="new-key-0001"):
    return conn.execute(text(
        "INSERT INTO jobs (organization_id, brand_id, kind, schema_version, idempotency_key, request_hash,"
        " created_by, input) VALUES (:o, :b, :k, 'v', :key, 'h', :u, CAST(:i AS jsonb)) RETURNING id"),
        {"o": ids["orgs"]["aurora-studio"], "b": ids["brands"]["cafe-lumen"], "k": kind, "key": key,
         "u": ids["users"]["owner@aurora.test"], "i": job_input}).scalar_one()


def _insert_usage(conn, ids, job_id, *, requested_model, attempt=9):
    conn.execute(text(
        "INSERT INTO usage_events (organization_id, job_id, attempt, kind, outcome, usage_source,"
        " resources_null_reason, tokens_null_reason, cost_null_reason, requested_model)"
        " VALUES (:o, :j, :a, 'job_attempt', 'x', 'test', 'r', 'r', 'r', :m)"),
        {"o": ids["orgs"]["aurora-studio"], "j": job_id, "a": attempt, "m": requested_model})


def test_upgrade_from_0011_keeps_every_row_and_applies_defaults(db):
    owner, settings = db["owner"], db["settings"]
    at_0011, rows_before = _schema(owner), _rows(owner, without=False)
    assert at_0011["revision"] == "0011" and len(rows_before["jobs"]) == 3 and len(rows_before["usage_events"]) == 3
    assert not {"input", "requested_model"} & {c[0] for c in at_0011["jobs.columns"] + at_0011["usage_events.columns"]}

    upgrade(settings, DATABASE, "head")
    at_head = _schema(owner)
    assert at_head["revision"] == HEAD == "0012"
    # Every pre-existing value of every pre-existing column is unchanged.
    assert _rows(owner, without=True) == rows_before
    with owner.connect() as conn:
        assert [tuple(r) for r in conn.execute(text("SELECT DISTINCT input::text FROM jobs"))] == [("{}",)]
        assert conn.execute(text("SELECT count(*) FROM usage_events WHERE requested_model IS NOT NULL")).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM usage_events")).scalar() == 3
    names = {c[0]: c for c in at_head["jobs.columns"]}
    assert names["input"][1:3] == ("jsonb", "NO") and "'{}'" in names["input"][3]
    assert {c[0]: c for c in at_head["usage_events.columns"]}["requested_model"][2] == "YES"


def test_constraints_of_the_new_columns(db):
    owner, ids = db["owner"], db["ids"]
    upgrade(db["settings"], DATABASE, "head")

    def refused(constraint, fn):
        with pytest.raises(IntegrityError, match=constraint):
            with owner.begin() as conn:
                fn(conn)

    refused("jobs_kind_check", lambda c: _insert_job(c, ids, kind="x"))
    refused("jobs_kind_check", lambda c: _insert_job(c, ids, kind="run_shell"))
    refused("jobs_input_object", lambda c: _insert_job(c, ids, job_input="[]"))
    refused("jobs_input_object", lambda c: _insert_job(c, ids, job_input='"text"'))
    refused("jobs_input_object", lambda c: _insert_job(c, ids, job_input="null"))
    refused("jobs_input_object", lambda c: _insert_job(c, ids, job_input=json.dumps({"k": "x" * 8184})))
    with owner.begin() as conn:
        c = conn
        job = _insert_job(c, ids, job_input="{}", key="ok-key-0001")
        c.execute(text("SAVEPOINT s"))
        for bad in ("", "m" * 121):
            with pytest.raises(IntegrityError, match="usage_requested_model_length"):
                _insert_usage(c, ids, job, requested_model=bad)
            c.execute(text("ROLLBACK TO SAVEPOINT s"))
        _insert_usage(c, ids, job, requested_model="m" * 120)
        _insert_usage(c, ids, job, requested_model=None, attempt=10)
        # The boundaries: exactly 8192 bytes of input text, and the new kind.
        exact = _insert_job(c, ids, kind="structured_summary", job_input=json.dumps({"k": "x" * 8183}),
                            key="exact-key-0001")
        assert c.execute(text("SELECT octet_length(input::text) FROM jobs WHERE id = :j"), {"j": exact}).scalar() == 8192
        c.execute(text("DELETE FROM usage_events WHERE job_id = :j"), {"j": job})
        c.execute(text("DELETE FROM jobs WHERE id IN (:a, :b)"), {"a": job, "b": exact})


def test_downgrade_without_new_data_restores_0011_exactly_and_upgrade_works_again(db):
    owner, settings = db["owner"], db["settings"]
    downgrade(settings, DATABASE, "0011")
    at_0011 = _schema(owner)
    assert at_0011["revision"] == "0011"
    rows_0011 = _rows(owner, without=False)
    upgrade(settings, DATABASE, "head")
    at_head = _schema(owner)
    downgrade(settings, DATABASE, "0011")
    assert _schema(owner) == at_0011 and _rows(owner, without=False) == rows_0011
    # The restored schema is the 0011 one: no new columns, the old kind check.
    assert not {"input", "requested_model"} & {c[0] for c in at_0011["jobs.columns"] + at_0011["usage_events.columns"]}
    assert ("jobs_kind_check", "c", "CHECK ((kind = 'brand_snapshot'::text))") in at_0011["jobs.constraints"]
    assert not [c for c in at_0011["jobs.constraints"] + at_0011["usage_events.constraints"]
                if c[0] in ("jobs_input_object", "usage_requested_model_length")]
    upgrade(settings, DATABASE, "head")
    assert _schema(owner) == at_head


@pytest.mark.parametrize("blocker", ["new_kind_job", "non_empty_input", "requested_model"])
def test_downgrade_is_refused_whole_once_new_facts_exist(db, blocker):
    owner, ids, settings = db["owner"], db["ids"], db["settings"]
    upgrade(settings, DATABASE, "head")
    with owner.begin() as conn:
        if blocker == "new_kind_job":
            _insert_job(conn, ids, kind="structured_summary", job_input="{}", key="blocker-k-0001")
        elif blocker == "non_empty_input":
            _insert_job(conn, ids, job_input='{"fake_behavior": "ok"}', key="blocker-k-0002")
        else:
            job = conn.execute(text("SELECT id FROM jobs ORDER BY idempotency_key LIMIT 1")).scalar_one()
            _insert_usage(conn, ids, job, requested_model="m-1")
    schema, rows = _schema(owner), _rows(owner, without=False)

    for target in ("0011", "0010", "base"):  # also further back: the path goes through this step
        with pytest.raises(Exception, match="downgrade to 0011 refused") as refusal:
            downgrade(settings, DATABASE, target)
        assert "Restore a backup" in str(refusal.value)
        assert _schema(owner) == schema and _rows(owner, without=False) == rows
        assert schema["revision"] == "0012"

    # Clean up (schema owner, tests only) and prove the way back is open again.
    with owner.begin() as conn:
        conn.execute(text("DELETE FROM usage_events WHERE requested_model IS NOT NULL"))
        conn.execute(text("DELETE FROM jobs WHERE idempotency_key LIKE 'blocker-k-%'"))
    downgrade(settings, DATABASE, "0011")
    assert _schema(owner)["revision"] == "0011"
    upgrade(settings, DATABASE, "head")
