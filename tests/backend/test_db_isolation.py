"""Tenant isolation at the database layer, using the restricted runtime roles
directly (no API). This is the defence that still holds if application code
forgets a filter."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError

from glowlabs.db.engine import tenant_tx

TENANT_TABLES = ("brands", "jobs", "job_results", "audit_events", "usage_events")


def _make_job(owner_engine, ids, org_key: str, brand_key: str) -> uuid.UUID:
    """Insert a finished job with result, audit and usage rows, as schema owner."""
    org, brand = ids[org_key], ids[brand_key]
    user = next(iter(ids["users"].values()))
    with owner_engine.begin() as conn:
        job = conn.execute(
            text(
                "INSERT INTO jobs (organization_id, brand_id, kind, schema_version, status,"
                " idempotency_key, request_hash, created_by)"
                " VALUES (:o, :b, 'brand_snapshot', 'brand_snapshot.v1', 'succeeded', :k, 'h', :u)"
                " RETURNING id"
            ),
            {"o": org, "b": brand, "k": uuid.uuid4().hex, "u": user},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO job_results (job_id, organization_id, schema_version, result,"
                " result_hash, attempt, fencing_token)"
                " VALUES (:j, :o, 'brand_snapshot.v1', '{}'::jsonb, 'h', 1, 1)"
            ),
            {"j": job, "o": org},
        )
        conn.execute(
            text(
                "INSERT INTO audit_events (organization_id, actor_label, action, entity_type, job_id)"
                " VALUES (:o, 'test', 'job.succeeded', 'job', :j)"
            ),
            {"j": job, "o": org},
        )
        conn.execute(
            text(
                "INSERT INTO usage_events (organization_id, job_id, attempt, kind, outcome,"
                " usage_source, duration_ms, resources_null_reason, tokens_null_reason,"
                " cost_null_reason) VALUES (:o, :j, 1, 'job_attempt', 'succeeded', 'test', 5,"
                " 'test', 'no_ai_invocation', 'local_compute_not_metered')"
            ),
            {"j": job, "o": org},
        )
    return job


@pytest.mark.parametrize("role", ["glowlabs_app", "glowlabs_worker", "glowlabs_migrator"])
def test_runtime_roles_cannot_bypass_rls(owner_engine, role):
    with owner_engine.connect() as conn:
        row = conn.execute(
            text("SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole FROM pg_roles"
                 " WHERE rolname = :r"),
            {"r": role},
        ).one()
    assert tuple(row) == (False, False, False, False)


@pytest.mark.parametrize("engine_name", ["app_engine", "worker_engine"])
def test_runtime_roles_own_no_tables(owner_engine, engine_name, request):
    engine = request.getfixturevalue(engine_name)
    with engine.connect() as conn:
        me = conn.execute(text("SELECT current_user")).scalar()
    with owner_engine.connect() as conn:
        owned = conn.execute(
            text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tableowner = :r"),
            {"r": me},
        ).scalar()
    assert owned == 0


def test_no_context_means_no_rows(app_engine, owner_engine, ids):
    _make_job(owner_engine, ids, "org_a", "brand_a")
    _make_job(owner_engine, ids, "org_b", "brand_b")
    with app_engine.connect() as conn:
        for table in (*TENANT_TABLES, "organizations", "memberships", "users", "sessions"):
            assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table


def test_context_scopes_every_tenant_table(app_engine, owner_engine, ids):
    job_a = _make_job(owner_engine, ids, "org_a", "brand_a")
    job_b = _make_job(owner_engine, ids, "org_b", "brand_b")
    with tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
        for table in TENANT_TABLES:
            orgs = conn.execute(text(f"SELECT DISTINCT organization_id FROM {table}")).scalars().all()
            assert orgs == [ids["org_a"]], table
        # Asking for tenant B's rows by primary key finds nothing.
        assert conn.execute(text("SELECT count(*) FROM brands WHERE id = :i"), {"i": ids["brand_b"]}).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM jobs WHERE id = :i"), {"i": job_b}).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM job_results WHERE job_id = :i"), {"i": job_b}).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM usage_events WHERE job_id = :i"), {"i": job_b}).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM jobs WHERE id = :i"), {"i": job_a}).scalar() == 1


def test_context_does_not_leak_across_pooled_connections(app_engine, ids):
    with tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
        assert conn.execute(text("SELECT count(*) FROM brands")).scalar() == 2
    # Same pool, next checkout, no context set.
    for _ in range(10):
        with app_engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM brands")).scalar() == 0


def test_cannot_write_into_another_tenant(app_engine, owner_engine, ids):
    with pytest.raises(DBAPIError, match="row-level security"):
        with tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
            conn.execute(
                text("INSERT INTO brands (organization_id, name, slug) VALUES (:o, 'x', 'x')"),
                {"o": ids["org_b"]},
            )
    with tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
        changed = conn.execute(
            text("UPDATE brands SET name = 'hijacked' WHERE id = :i"), {"i": ids["brand_b"]}
        ).rowcount
    assert changed == 0
    with pytest.raises(DBAPIError, match="row-level security"):
        with tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
            conn.execute(
                text("UPDATE brands SET organization_id = :o WHERE id = :i"),
                {"o": ids["org_b"], "i": ids["brand_a"]},
            )
    with owner_engine.connect() as conn:
        name = conn.execute(text("SELECT name FROM brands WHERE id = :i"), {"i": ids["brand_b"]}).scalar()
    assert name == "Fjord Outdoor"


def test_composite_fk_rejects_cross_tenant_reference(owner_engine, ids):
    """Even the schema owner (who bypasses RLS) cannot attach tenant B's brand
    to a job of tenant A."""
    user = next(iter(ids["users"].values()))
    with pytest.raises(IntegrityError):
        with owner_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO jobs (organization_id, brand_id, kind, schema_version,"
                    " idempotency_key, request_hash, created_by)"
                    " VALUES (:o, :b, 'brand_snapshot', 'v', 'cross-tenant-key', 'h', :u)"
                ),
                {"o": ids["org_a"], "b": ids["brand_b"], "u": user},
            )


def test_audit_and_usage_are_append_only_for_runtime_roles(app_engine, worker_engine, owner_engine, ids):
    _make_job(owner_engine, ids, "org_a", "brand_a")
    for engine in (app_engine, worker_engine):
        for statement in (
            "UPDATE audit_events SET action = 'tampered'",
            "DELETE FROM audit_events",
            "UPDATE usage_events SET duration_ms = 0",
            "DELETE FROM usage_events",
            "DELETE FROM job_results",
        ):
            with pytest.raises(ProgrammingError, match="permission denied"):
                with tenant_tx(engine, org_id=ids["org_a"]) as conn:
                    conn.execute(text(statement))


def test_privileged_functions_are_not_available_to_the_wrong_role(app_engine, worker_engine):
    with pytest.raises(ProgrammingError, match="permission denied"):
        with app_engine.begin() as conn:
            conn.execute(text("SELECT * FROM claim_next_job('intruder', 30)"))
    with pytest.raises(ProgrammingError, match="permission denied"):
        with worker_engine.begin() as conn:
            conn.execute(text("SELECT * FROM auth_find_user('owner@aurora.test')"))
    for table in ("users", "sessions", "memberships", "organizations"):
        with pytest.raises(ProgrammingError, match="permission denied"):
            with worker_engine.begin() as conn:
                conn.execute(text(f"SELECT * FROM {table}"))


def test_user_sees_only_self_and_own_memberships(app_engine, ids):
    alice = ids["users"]["owner@aurora.test"]
    with tenant_tx(app_engine, user_id=alice) as conn:
        assert conn.execute(text("SELECT email FROM users")).scalars().all() == ["owner@aurora.test"]
        assert conn.execute(text("SELECT organization_id FROM memberships")).scalars().all() == [ids["org_a"]]
        assert conn.execute(text("SELECT slug FROM organizations")).scalars().all() == ["aurora-studio"]


def test_worker_role_is_tenant_scoped_after_claim(worker_engine, owner_engine, ids):
    _make_job(owner_engine, ids, "org_a", "brand_a")
    _make_job(owner_engine, ids, "org_b", "brand_b")
    with worker_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM jobs")).scalar() == 0
    with tenant_tx(worker_engine, org_id=ids["org_b"]) as conn:
        assert conn.execute(text("SELECT DISTINCT organization_id FROM jobs")).scalars().all() == [ids["org_b"]]
        assert conn.execute(text("SELECT count(*) FROM brands")).scalar() == 1
