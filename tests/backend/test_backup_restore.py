"""Backup with pg_dump, restore into an empty database, verify the data and
that tenant isolation is still enforced in the restored copy."""

import hashlib
import os
import shutil
import subprocess

import pytest
from sqlalchemy import create_engine, text

from conftest import TEST_DB, submit
from glowlabs.config import REPO_ROOT
from glowlabs.db.engine import make_engine, tenant_tx
from glowlabs.db.provision import provision
from glowlabs.worker.main import Worker

RESTORE_DB = "glowlabs_test_restore"
TABLES = ("users", "sessions", "organizations", "memberships", "brands", "jobs",
          "job_results", "audit_events", "usage_events", "brand_goals", "budgets",
          "budget_reservations", "budget_ledger", "assets", "alembic_version")


def _pg_tool(name: str) -> str | None:
    local = REPO_ROOT / ".local" / "pgsql" / "bin" / f"{name}.exe"
    return str(local) if local.exists() else shutil.which(name)


def _fingerprint(engine) -> dict[str, tuple[int, str]]:
    """Row count and content hash per table (rows ordered, serialized as text)."""
    out = {}
    with engine.connect() as conn:
        for table in TABLES:
            rows = conn.execute(text(f"SELECT t::text FROM {table} t ORDER BY 1")).scalars().all()
            out[table] = (len(rows), hashlib.sha256("\n".join(rows).encode()).hexdigest())
    return out


def test_backup_restore_roundtrip(alice, bob, ids, settings, worker_engine, owner_engine, tmp_path):
    pg_dump, pg_restore = _pg_tool("pg_dump"), _pg_tool("pg_restore")
    if not (pg_dump and pg_restore):
        pytest.skip("pg_dump/pg_restore not available")

    # Real data for both tenants.
    job_a = submit(alice, ids["org_a"], ids["brand_a"]).json()["id"]
    submit(bob, ids["org_b"], ids["brand_b"])
    worker = Worker(settings, worker_engine)
    assert worker.run_once() and worker.run_once()
    before = _fingerprint(owner_engine)
    assert before["job_results"][0] == 2

    env = {**os.environ, "PGPASSWORD": settings.db_migrator_password}
    conn_args = ["-h", settings.db_host, "-p", str(settings.db_port), "-U", "glowlabs_migrator"]
    dump = tmp_path / "glowlabs.dump"
    subprocess.run([pg_dump, *conn_args, "-Fc", "-f", str(dump), TEST_DB], check=True, env=env)
    assert dump.stat().st_size > 0

    provision(settings, RESTORE_DB, drop=True)  # empty database, same roles
    restored_owner = create_engine(settings.db_url("migrator", RESTORE_DB))
    restored_app = make_engine(settings, "app", RESTORE_DB)
    try:
        subprocess.run(
            [pg_restore, *conn_args, "-d", RESTORE_DB, "--exit-on-error", "--single-transaction", str(dump)],
            check=True, env=env,
        )
        # Same rows, same content, same schema version.
        assert _fingerprint(restored_owner) == before

        # Isolation survived the restore: policies and grants came back too.
        with restored_app.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM brands")).scalar() == 0
        with tenant_tx(restored_app, org_id=ids["org_a"]) as conn:
            assert conn.execute(text("SELECT DISTINCT organization_id FROM brands")).scalars().all() == [ids["org_a"]]
            assert conn.execute(text("SELECT job_id FROM job_results")).scalars().all() == [
                __import__("uuid").UUID(job_a)]
        with restored_owner.connect() as conn:
            policies = conn.execute(text("SELECT count(*) FROM pg_policies WHERE schemaname = 'public'")).scalar()
        with owner_engine.connect() as conn:
            assert policies == conn.execute(
                text("SELECT count(*) FROM pg_policies WHERE schemaname = 'public'")).scalar()
    finally:
        restored_owner.dispose()
        restored_app.dispose()
        admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{RESTORE_DB}" WITH (FORCE)'))
        admin.dispose()
