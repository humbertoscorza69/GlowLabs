"""Forward migrations applied to a database that already holds data: existing
rows must come through unchanged."""

import hashlib
from datetime import date
from decimal import Decimal

import psycopg
import pytest
from alembic import command
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from budget_helpers import ACTOR, FakeProvider
from glowlabs.budgets import service
from glowlabs.budgets.metered import run_metered
from glowlabs.db.engine import make_engine, tenant_tx
from glowlabs.db.migrate import alembic_config, upgrade
from glowlabs.db.provision import provision
from glowlabs.seed import seed
from test_migrations import EXPECTED_TABLES, HEAD

DATABASE = "glowlabs_test_upgrade_0003"
EXISTING = ("users", "organizations", "memberships", "brands", "jobs", "job_results",
            "audit_events", "usage_events")


# Tables that later migrations extend with new columns: compare the columns
# that existed at 0003 (the additions are covered by their own tests).
_COLUMNS_AT_0003 = {
    "users": "id, email, display_name, password_hash, is_active, created_at",
    "memberships": "organization_id, user_id, role, created_at",
    # 0012 added jobs.input and usage_events.requested_model.
    "jobs": "id, organization_id, brand_id, kind, schema_version, status, idempotency_key,"
            " request_hash, attempt, max_attempts, fencing_token, lease_owner, lease_expires_at,"
            " run_after, progress, progress_stage, error, created_by, created_at, started_at,"
            " finished_at, cancel_requested_at",
    "usage_events": "id, organization_id, job_id, attempt, kind, outcome, usage_source, duration_ms,"
                    " cpu_user_ms, cpu_system_ms, peak_memory_bytes, resources_null_reason, provider,"
                    " model, input_tokens, output_tokens, tokens_null_reason, cost_amount,"
                    " cost_currency, cost_kind, cost_null_reason, created_at",
}


def _fingerprint(engine) -> dict[str, tuple[int, str]]:
    out = {}
    with engine.connect() as conn:
        for table in EXISTING:
            columns = _COLUMNS_AT_0003.get(table)
            select = f"row({columns})::text" if columns else "t::text"
            rows = conn.execute(text(f"SELECT {select} FROM {table} t ORDER BY 1")).scalars().all()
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


LEGACY_DB = "glowlabs_test_upgrade_0006"
_OLD_COLUMNS = (
    "id, organization_id, budget_id, job_id, operation_key, request_hash, description,"
    " amount_reserved, currency, status, dispatched_at, actual_amount, resolution_reason,"
    " resolution_note, resolved_by, expires_at, created_by, actor_label, created_at, updated_at, closed_at"
)
# (key, status, dispatched, actual, reason, closed): every state a reservation
# written by revision 0006 can be in.
_LEGACY_ROWS = (
    ("shared-key-0001", "reserved", False, None, None, False),
    ("dispatched-0001", "reserved", True, None, None, False),
    ("settled-0001", "settled", True, "0.5", None, True),
    ("released-0001", "released", False, None, "provider_rejected_request", True),
    ("unresolved-0001", "reconciliation_required", True, None, "outcome_unknown_after_dispatch", False),
)


def _reservations(engine) -> list[str]:
    with engine.connect() as conn:
        return list(conn.execute(text(
            f"SELECT row({_OLD_COLUMNS})::text FROM budget_reservations ORDER BY id")).scalars())


def test_upgrade_from_0006_keeps_reservations_and_marks_them_legacy(settings):
    """FND-R1/R2 compatibility policy: reservations made before 0007 keep the
    identity they may have been sent with, and are never executed, looked up
    or replayed by the application."""
    provision(settings, LEGACY_DB, drop=True)
    engine = create_engine(settings.db_url("migrator", LEGACY_DB))
    worker = make_engine(settings, "worker", LEGACY_DB)
    month = date.today().replace(day=1)
    try:
        upgrade(settings, LEGACY_DB, "0006")
        with engine.begin() as conn:
            ids = seed(conn, "test-only-password-not-a-secret")
            orgs = [ids["orgs"]["aurora-studio"], ids["orgs"]["boreal-media"]]
            for org in orgs:
                budget = conn.execute(text(
                    "INSERT INTO budgets (organization_id, category, period_month, currency, limit_amount)"
                    " VALUES (:o, 'research', :m, 'USD', 10) RETURNING id"), {"o": org, "m": month}).scalar()
                for key, status, dispatched, actual, reason, closed in _LEGACY_ROWS:
                    conn.execute(text(
                        "INSERT INTO budget_reservations (organization_id, budget_id, operation_key,"
                        " request_hash, amount_reserved, currency, status, dispatched_at, actual_amount,"
                        " resolution_reason, expires_at, actor_label, closed_at)"
                        " VALUES (:o, :b, :k, 'h', 1, 'USD', :s, CASE WHEN :d THEN now() END, :a, :r,"
                        " now() - interval '1 hour', 'old', CASE WHEN :c THEN now() END)"),
                        {"o": org, "b": budget, "k": key, "s": status, "d": dispatched,
                         "a": Decimal(actual) if actual else None, "r": reason, "c": closed})
        before = _reservations(engine)
        assert len(before) == 10

        upgrade(settings, LEGACY_DB, "head")

        assert _reservations(engine) == before  # nothing that existed was rewritten
        with engine.connect() as conn:
            marks = conn.execute(text(
                "SELECT DISTINCT provider_identity_scheme, provider_operation_id = operation_key,"
                " request_fingerprint IS NULL FROM budget_reservations")).all()
        assert [tuple(m) for m in marks] == [("legacy_operation_key", True, True)]

        def run(org, key, provider):
            return run_metered(
                lambda: tenant_tx(worker, org_id=org), provider, org_id=org, category="research",
                provider=None, estimate=Decimal("1"), currency="USD", operation_key=key,
                actor=ACTOR, on=date.today(), request=None,
            )

        # A legacy key is refused in every state: no execution, no lookup under
        # the old tenant-unsafe identity, no replay, nothing written.
        provider = FakeProvider()
        for org in orgs:
            for key, *_ in _LEGACY_ROWS:
                with pytest.raises(service.LegacyReservation):
                    run(org, key, provider)
        assert provider.executed == [] and provider.lookups == []
        assert _reservations(engine) == before

        # Open legacy reservations are closed by the existing sweep: released
        # if never dispatched, held for reconciliation if a charge may exist.
        with engine.begin() as conn:
            assert conn.execute(text("SELECT budget_expire_stale_reservations()")).scalar() == 4
            closed = conn.execute(text(
                "SELECT DISTINCT operation_key, status FROM budget_reservations"
                " WHERE operation_key IN ('shared-key-0001', 'dispatched-0001') ORDER BY 1")).all()
        assert [tuple(c) for c in closed] == [
            ("dispatched-0001", "reconciliation_required"), ("shared-key-0001", "released")]

        # Legacy rows have no fingerprint, so they do not stop a downgrade:
        # down to 0006 and up again, rows stay and all of them are legacy.
        command.downgrade(alembic_config(settings, LEGACY_DB), "0006")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM budget_reservations")).scalar() == 10
        upgrade(settings, LEGACY_DB, "head")
        with engine.connect() as conn:
            assert conn.execute(text(
                "SELECT count(*) FROM budget_reservations WHERE provider_identity_scheme"
                " = 'legacy_operation_key' AND request_fingerprint IS NULL")).scalar() == 10

        # New operations get the reservation-scoped identity, per tenant.
        for org in orgs:
            run(org, "after-upgrade-0001", provider)
        with engine.connect() as conn:
            fresh = conn.execute(text(
                "SELECT provider_identity_scheme, provider_operation_id = 'glr1-' || id::text,"
                " provider_operation_id FROM budget_reservations"
                " WHERE operation_key = 'after-upgrade-0001'")).all()
        assert [tuple(f)[:2] for f in fresh] == [("reservation_v1", True)] * 2
        assert sorted(provider.executed) == sorted(f[2] for f in fresh)

        # With those version 2 reservations the same downgrade is refused whole.
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            command.downgrade(alembic_config(settings, LEGACY_DB), "0006")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == HEAD
            assert conn.execute(text("SELECT count(*) FROM budget_reservations")).scalar() == 12
    finally:
        worker.dispose()
        engine.dispose()
        admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{LEGACY_DB}" WITH (FORCE)'))
        admin.dispose()


V1_DB = "glowlabs_test_upgrade_0007"
_NEW_ROW = (
    "INSERT INTO budget_reservations (organization_id, budget_id, operation_key, request_hash,"
    " request_fingerprint, amount_reserved, currency, status, dispatched_at, actual_amount,"
    " resolution_reason, expires_at, actor_label, closed_at)"
    " VALUES (:o, :b, :k, 'h', :f, 1, 'USD', :s, CASE WHEN :d THEN now() END, :a, :r,"
    " now() + interval '1 hour', 'old', CASE WHEN :c THEN now() END)"
)


def test_upgrade_from_0007_keeps_v1_fingerprints_and_accepts_v2(settings):
    """FND-R2a: 0008 only widens the format check. Stored v1 fingerprints and
    provider identities are not touched, in any reservation state."""
    provision(settings, V1_DB, drop=True)
    engine = create_engine(settings.db_url("migrator", V1_DB))
    v1, v2 = "v1:" + "a" * 64, "v2:" + "b" * 64

    def insert(key, fingerprint, row=_LEGACY_ROWS[0]):
        _, status, dispatched, actual, reason, closed = row
        with engine.begin() as conn:
            conn.execute(text(_NEW_ROW), {
                "o": org, "b": budget, "k": key, "f": fingerprint, "s": status, "d": dispatched,
                "a": Decimal(actual) if actual else None, "r": reason, "c": closed})

    def snapshot():
        with engine.connect() as conn:
            return list(conn.execute(text(
                "SELECT t::text FROM budget_reservations t ORDER BY id")).scalars())

    try:
        upgrade(settings, V1_DB, "0007")
        with engine.begin() as conn:
            ids = seed(conn, "test-only-password-not-a-secret")
            org = ids["orgs"]["aurora-studio"]
            budget = conn.execute(text(
                "INSERT INTO budgets (organization_id, category, period_month, currency, limit_amount)"
                " VALUES (:o, 'research', :m, 'USD', 10) RETURNING id"),
                {"o": org, "m": date.today().replace(day=1)}).scalar()
        for row in _LEGACY_ROWS:  # one v1 reservation in every state
            insert(row[0], v1, row)
        with pytest.raises(IntegrityError):  # revision 0007 knows v1 only
            insert("v2-too-early-0001", v2)
        before = snapshot()
        assert len(before) == 5

        upgrade(settings, V1_DB, "head")

        assert snapshot() == before  # every column of every row, updated_at included
        insert("v2-accepted-0001", v2)
        insert("v1-still-valid-0001", v1)
        for bad in ("v3:" + "c" * 64, "v2:" + "b" * 63, "v2:" + "B" * 64, "b" * 64):
            with pytest.raises(IntegrityError):
                insert("bad-format-0001", bad)

        # Going back with a v2 row present is refused and changes nothing
        # (FND-R2b; the full policy is in test_migration_0008_downgrade.py).
        at_head = snapshot()
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            command.downgrade(alembic_config(settings, V1_DB), "0007")
        assert snapshot() == at_head and len(at_head) == 7
        with engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == HEAD
    finally:
        engine.dispose()
        admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{V1_DB}" WITH (FORCE)'))
        admin.dispose()
