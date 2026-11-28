"""Forward migrations applied to a database that is already at revision 0003
and holds data: existing rows must come through unchanged."""

import hashlib

from sqlalchemy import create_engine, text

from glowlabs.db.migrate import upgrade
from glowlabs.db.provision import provision
from glowlabs.seed import seed
from test_migrations import EXPECTED_TABLES, HEAD

DATABASE = "glowlabs_test_upgrade_0003"
EXISTING = ("users", "organizations", "memberships", "brands", "jobs", "job_results",
            "audit_events", "usage_events")


def _fingerprint(engine) -> dict[str, tuple[int, str]]:
    out = {}
    with engine.connect() as conn:
        for table in EXISTING:
            rows = conn.execute(text(f"SELECT t::text FROM {table} t ORDER BY 1")).scalars().all()
            out[table] = (len(rows), hashlib.sha256("\n".join(rows).encode()).hexdigest())
    return out


def test_upgrade_from_0003_keeps_existing_data(settings):
    provision(settings, DATABASE, drop=True)
    engine = create_engine(settings.db_url("migrator", DATABASE))
    try:
        upgrade(settings, DATABASE, "0003")
        with engine.begin() as conn:
            ids = seed(conn, "test-only-password-not-a-secret")
            user = conn.execute(text("SELECT id FROM users ORDER BY email LIMIT 1")).scalar()
            for n, (org, brand) in enumerate(
                [("aurora-studio", "cafe-lumen"), ("boreal-media", "fjord-outdoor")]
            ):
                conn.execute(
                    text("INSERT INTO jobs (organization_id, brand_id, kind, schema_version,"
                         " idempotency_key, request_hash, created_by)"
                         " VALUES (:o, :b, 'brand_snapshot', 'brand_snapshot.v1', :k, 'h', :u)"),
                    {"o": ids["orgs"][org], "b": ids["brands"][brand], "k": f"forward-{n}", "u": user},
                )
            # One claimed and abandoned attempt: audit and usage rows exist too.
            conn.execute(text("SELECT * FROM claim_next_job('worker', 30)"))
            conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 hour'"
                              " WHERE status = 'running'"))
            conn.execute(text("SELECT * FROM claim_next_job('worker', 30)"))
        before = _fingerprint(engine)
        assert before["jobs"][0] == 2 and before["usage_events"][0] == 1

        upgrade(settings, DATABASE, "head")

        assert _fingerprint(engine) == before
        with engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == HEAD
            tables = set(conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars())
            assert tables == EXPECTED_TABLES
            for table in sorted(EXPECTED_TABLES - set(EXISTING) - {"alembic_version", "sessions"}):
                assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table
            without_rls = conn.execute(text(
                "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace"
                " AND relkind = 'r' AND NOT relrowsecurity AND relname <> 'alembic_version'"
            )).scalars().all()
            assert without_rls == []
            # The queue still works after the upgrade.
            conn.execute(text("SELECT * FROM claim_next_job('worker', 30)"))
    finally:
        engine.dispose()
        admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{DATABASE}" WITH (FORCE)'))
        admin.dispose()
