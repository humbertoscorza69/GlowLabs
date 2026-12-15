"""Migrations against a clean database (the session fixture already built
``glowlabs_test`` from empty; these tests add stepwise and round-trip checks)."""

from sqlalchemy import create_engine, text

from glowlabs.db.migrate import alembic_config, upgrade
from glowlabs.db.provision import provision

HEAD = "0017"

EXPECTED_TABLES = {
    "users", "sessions", "organizations", "memberships", "brands",
    "jobs", "job_results", "audit_events", "usage_events", "alembic_version", "brand_goals",
    "budgets", "budget_reservations", "budget_ledger", "assets", "invitations",
    "conversation_events", "contacts", "reply_intents", "handoffs",
    "meta_oauth_states", "instagram_connections", "instagram_media",
    "instagram_invitations", "instagram_invitation_states", "instagram_imports",
    "instagram_pending_replacements",
}


def _tables(engine) -> set[str]:
    with engine.connect() as conn:
        return set(
            conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            ).scalars()
        )


def test_clean_database_is_at_head(owner_engine):
    assert _tables(owner_engine) == EXPECTED_TABLES
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == HEAD


def test_every_tenant_table_has_rls_enabled(owner_engine):
    with owner_engine.connect() as conn:
        without_rls = conn.execute(
            text(
                "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace"
                " AND relkind = 'r' AND NOT relrowsecurity AND relname <> 'alembic_version'"
            )
        ).scalars().all()
    assert without_rls == []


def test_stepwise_upgrade_and_downgrade_roundtrip(settings):
    from alembic import command

    database = "glowlabs_test_migrations"
    provision(settings, database, drop=True)
    engine = create_engine(settings.db_url("migrator", database))
    try:
        upgrade(settings, database, "0001")  # previous version first
        assert "jobs" not in _tables(engine)
        assert "brands" in _tables(engine)

        upgrade(settings, database, "head")  # then from previous version to head
        assert _tables(engine) == EXPECTED_TABLES

        command.downgrade(alembic_config(settings, database), "base")
        assert _tables(engine) == {"alembic_version"}

        upgrade(settings, database, "head")
        assert _tables(engine) == EXPECTED_TABLES
    finally:
        engine.dispose()
        admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)'))
        admin.dispose()


def test_upgrade_of_an_existing_0002_database_with_abandoned_attempts(settings):
    """A database that already ran the 0002 queue: its abandoned attempts are
    backfilled once, and the replaced function records new ones."""
    from alembic import command

    from glowlabs.seed import seed

    database = "glowlabs_test_upgrade_0002"
    provision(settings, database, drop=True)
    engine = create_engine(settings.db_url("migrator", database))

    def usage(job) -> list[tuple]:
        with engine.connect() as conn:
            return [tuple(r) for r in conn.execute(
                text("SELECT attempt, outcome, usage_source, duration_ms, resources_null_reason,"
                     " tokens_null_reason, cost_null_reason FROM usage_events"
                     " WHERE job_id = :j ORDER BY attempt"), {"j": job})]

    unknown = (None, "unknown_attempt_abandoned", "unknown_attempt_abandoned",
               "unknown_attempt_abandoned")
    try:
        upgrade(settings, database, "0002")
        with engine.begin() as conn:
            ids = seed(conn, "test-only-password-not-a-secret")
            org, brand = ids["orgs"]["aurora-studio"], ids["brands"]["cafe-lumen"]
            user = conn.execute(text("SELECT id FROM users ORDER BY email LIMIT 1")).scalar()
            jobs = [conn.execute(
                text("INSERT INTO jobs (organization_id, brand_id, kind, schema_version,"
                     " idempotency_key, request_hash, created_by, created_at)"
                     " VALUES (:o, :b, 'brand_snapshot', 'brand_snapshot.v1', :k, 'h', :u,"
                     " now() + make_interval(secs => :n)) RETURNING id"),
                {"o": org, "b": brand, "k": f"upgrade-test-{n}", "u": user, "n": n},
            ).scalar() for n in (1, 2)]
        retried, cancelling = jobs

        def expire(job) -> None:
            with engine.begin() as conn:
                conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 hour'"
                                  " WHERE id = :j"), {"j": job})

        def claim() -> None:
            with engine.begin() as conn:
                conn.execute(text("SELECT * FROM claim_next_job('worker', 30)"))

        # 0002 behaviour: abandoned attempts are recovered without a usage row.
        claim()                 # first job, attempt 1
        expire(retried)
        claim()                 # recovers it: attempt 2
        expire(retried)
        claim()                 # recovers it again: attempt 3, lease still valid
        claim()                 # second job, attempt 1
        with engine.begin() as conn:
            conn.execute(text("UPDATE jobs SET status = 'cancel_requested' WHERE id = :j"),
                         {"j": cancelling})
        expire(cancelling)
        claim()                 # closes the second job as cancelled
        with engine.connect() as conn:
            assert conn.execute(text("SELECT status FROM jobs WHERE id = :j"),
                                {"j": cancelling}).scalar() == "cancelled"
        assert usage(retried) == [] and usage(cancelling) == []

        upgrade(settings, database, "head")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == HEAD
        # Every attempt that 0002 recovered is backfilled, once, as unknown.
        assert usage(retried) == [
            (1, "abandoned", "migration_0003_backfill", *unknown),
            (2, "abandoned", "migration_0003_backfill", *unknown),
        ]
        assert usage(cancelling) == [(1, "abandoned", "migration_0003_backfill", *unknown)]

        # The replaced function now records the abandonment itself: attempt 3
        # expires, the attempts are exhausted, the job is dead-lettered.
        expire(retried)
        claim()
        with engine.connect() as conn:
            assert conn.execute(text("SELECT status FROM jobs WHERE id = :j"),
                                {"j": retried}).scalar() == "dead_letter"
        assert usage(retried)[2] == (3, "abandoned", "queue_recovery", *unknown)

        # Re-applying the migration does not duplicate anything.
        command.downgrade(alembic_config(settings, database), "0002")
        upgrade(settings, database, "head")
        assert len(usage(retried)) == 3 and len(usage(cancelling)) == 1
        with engine.connect() as conn:
            privileges = conn.execute(text(
                "SELECT has_function_privilege('glowlabs_worker',"
                " 'claim_next_job(text, integer)', 'EXECUTE'),"
                " has_function_privilege('glowlabs_app',"
                " 'claim_next_job(text, integer)', 'EXECUTE')")).one()
        assert tuple(privileges) == (True, False)
    finally:
        engine.dispose()
        admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)'))
        admin.dispose()
