"""Review finding FND-R2b: the downgrade from 0008 to 0007 is refused, and
changes nothing, while any reservation carries a version 2 fingerprint; with
compatible data it works and leaves a valid 0007 schema. Own disposable
database; the shared test database is never downgraded."""

import importlib.util
import threading
import time
from datetime import date
from decimal import Decimal

import psycopg
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from budget_helpers import ACTOR, call, reserve
from glowlabs.budgets import service
from glowlabs.db.engine import make_engine
from glowlabs.db.migrate import MIGRATIONS_DIR, downgrade, upgrade
from glowlabs.db.provision import provision
from glowlabs.seed import seed
from test_migrations import HEAD

DATABASE = "glowlabs_test_downgrade_0008"
D = Decimal
V1 = "v1:" + "a" * 64
STATES = ("reserved", "dispatched", "unresolved", "settled", "released")
_V1_ROW = (
    "INSERT INTO budget_reservations (organization_id, budget_id, operation_key, request_hash,"
    " request_fingerprint, amount_reserved, currency, status, dispatched_at, actual_amount,"
    " resolution_reason, expires_at, actor_label, closed_at)"
    " VALUES (:o, :b, :k, 'h', :f, 1, 'USD', :s, CASE WHEN :d THEN now() END, :a, :r,"
    " now() + interval '1 hour', 'old', CASE WHEN :c THEN now() END)"
)
_V1_SHAPES = {  # state -> (status, dispatched, actual, reason, closed)
    "reserved": ("reserved", False, None, None, False),
    "dispatched": ("reserved", True, None, None, False),
    "unresolved": ("reconciliation_required", True, None, "timeout", False),
    "settled": ("settled", True, D("0.5"), None, True),
    "released": ("released", False, None, "provider_rejected_request", True),
}


class Db:
    def __init__(self, settings):
        self.settings = settings
        self.owner = create_engine(settings.db_url("migrator", DATABASE))
        self.app = make_engine(settings, "app", DATABASE)
        with self.owner.begin() as conn:
            ids = seed(conn, "test-only-password-not-a-secret")
        self.org = ids["orgs"]["aurora-studio"]
        self.brand = ids["brands"]["cafe-lumen"]

    def reset(self):
        """Back to head with no budget data, whatever the previous test left."""
        upgrade(self.settings, DATABASE, "head")
        with self.owner.begin() as conn:
            conn.execute(text("TRUNCATE budget_ledger, budget_reservations, budgets, jobs CASCADE"))
            self.budget = conn.execute(text(
                "INSERT INTO budgets (organization_id, category, period_month, currency, limit_amount)"
                " VALUES (:o, 'research', :m, 'USD', 100) RETURNING id"),
                {"o": self.org, "m": date.today().replace(day=1)}).scalar()

    def v2(self, key, state, job_id=None):
        row, _ = reserve(self.app, self.org, key, job_id=job_id, request={"price": D("1.50")})
        assert row["request_fingerprint"].startswith("v2:")
        if state in ("dispatched", "unresolved", "settled"):
            call(self.app, self.org, service.mark_dispatched, row["id"], ACTOR)
        if state == "unresolved":
            call(self.app, self.org, service.mark_uncertain, row["id"], "timeout", ACTOR)
        if state == "settled":
            call(self.app, self.org, service.settle, row["id"], D("0.5"), ACTOR)
        if state == "released":
            call(self.app, self.org, service.release, row["id"], "not_needed", ACTOR)
        return row

    def v1(self, key, state, fingerprint=V1):
        status, dispatched, actual, reason, closed = _V1_SHAPES[state]
        with self.owner.begin() as conn:
            conn.execute(text(_V1_ROW), {
                "o": self.org, "b": self.budget, "k": key, "f": fingerprint, "s": status,
                "d": dispatched, "a": actual, "r": reason, "c": closed})

    def scalar(self, sql, **params):
        with self.owner.connect() as conn:
            return conn.execute(text(sql), params).scalar()

    def state(self) -> dict:
        """Everything a refused downgrade must leave untouched."""
        with self.owner.connect() as conn:
            rows = lambda sql: [tuple(r) for r in conn.execute(text(sql))]  # noqa: E731
            return {
                "revision": rows("SELECT version_num FROM alembic_version"),
                "constraints": rows(
                    "SELECT conname, convalidated, pg_get_constraintdef(oid) FROM pg_constraint"
                    " WHERE conrelid = 'budget_reservations'::regclass ORDER BY conname"),
                "triggers": rows(
                    "SELECT tgname, tgenabled FROM pg_trigger WHERE NOT tgisinternal"
                    " AND tgrelid = 'budget_reservations'::regclass ORDER BY tgname"),
                "reservations": rows("SELECT t::text FROM budget_reservations t ORDER BY id"),
                "ledger": rows("SELECT t::text FROM budget_ledger t ORDER BY id"),
                "audit": rows("SELECT count(*) FROM audit_events"),
            }

    def format_check(self) -> tuple:
        with self.owner.connect() as conn:
            return tuple(conn.execute(text(
                "SELECT convalidated, pg_get_constraintdef(oid) FROM pg_constraint"
                " WHERE conname = 'reservation_fingerprint_format'")).one())

    def status(self, reservation_id) -> str:
        return self.scalar("SELECT status FROM budget_reservations WHERE id = :i", i=reservation_id)


@pytest.fixture(scope="module")
def downgrade_db(settings):
    provision(settings, DATABASE, drop=True)
    upgrade(settings, DATABASE, "head")
    db = Db(settings)
    yield db
    db.app.dispose()
    db.owner.dispose()
    admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{DATABASE}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture
def db(downgrade_db):
    downgrade_db.reset()
    yield downgrade_db
    downgrade_db.reset()


def _refused(db, target="0007", blocking=1, still_open=None):
    before = db.state()
    with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState) as refusal:
        downgrade(db.settings, DATABASE, target)
    message = str(refusal.value)
    assert f"downgrade to 0007 refused: {blocking} budget reservation(s)" in message
    if still_open is not None:
        assert f"({still_open} still open)" in message
    assert "Nothing was changed" in message and "Rolling back migration 0008" in message
    assert db.state() == before
    assert before["revision"] == [(HEAD,)]
    return before


@pytest.mark.parametrize("state", STATES)
def test_downgrade_is_refused_for_a_v2_reservation_in_any_state(db, state):
    row = db.v2("refused-0001", state)
    _refused(db, blocking=1, still_open=0 if state in ("settled", "released") else 1)
    assert db.format_check() == (True, "CHECK ((request_fingerprint ~ '^v[12]:[0-9a-f]{64}$'::text))")

    # After the refusal the reservation still completes its normal lifecycle.
    if state == "reserved":
        call(db.app, db.org, service.release, row["id"], "not_dispatched", ACTOR)
        assert db.status(row["id"]) == "released"
    elif state == "dispatched":
        call(db.app, db.org, service.mark_uncertain, row["id"], "timeout", ACTOR)
        call(db.app, db.org, service.settle, row["id"], D("0.75"), ACTOR)
        assert db.status(row["id"]) == "settled"
    elif state == "unresolved":
        call(db.app, db.org, service.release, row["id"], "checked", ACTOR, confirmed_no_charge=True)
        assert db.status(row["id"]) == "released"
    # A closed v2 reservation still blocks: reconciling is not a way to downgrade.
    _refused(db, blocking=1, still_open=0)
    assert db.scalar("SELECT provider_operation_id FROM budget_reservations WHERE id = :i",
                     i=row["id"]) == row["provider_operation_id"] == f"glr1-{row['id']}"


def test_downgrade_is_refused_for_mixed_data_and_from_any_later_target(db):
    for state in STATES:
        db.v1(f"old-{state}-0001", state)
    with db.owner.begin() as conn:
        job = conn.execute(text(
            "INSERT INTO jobs (organization_id, brand_id, kind, schema_version, idempotency_key,"
            " request_hash, created_by) SELECT :o, :b, 'brand_snapshot', 'brand_snapshot.v1',"
            " 'downgrade-job-1', 'h', id FROM users ORDER BY email LIMIT 1 RETURNING id"),
            {"o": db.org, "b": db.brand}).scalar()
    held = db.v2("new-job-0001", "dispatched", job_id=job)
    db.v2("new-open-0001", "reserved")
    db.v2("new-done-0001", "settled")

    _refused(db, blocking=3, still_open=2)
    # A longer downgrade passes through 0008 first and is refused as a whole.
    for target in ("0006", "base"):
        _refused(db, target=target, blocking=3, still_open=2)

    # The job-end trigger still closes the job's reservation.
    with db.owner.begin() as conn:
        conn.execute(text("UPDATE jobs SET status = 'cancelled', finished_at = now() WHERE id = :j"), {"j": job})
    assert db.status(held["id"]) == "reconciliation_required"
    assert db.scalar("SELECT status FROM jobs WHERE id = :j", j=job) == "cancelled"


def test_downgrade_with_v1_only_data_gives_a_valid_0007_and_upgrades_again(db):
    for state in STATES:
        db.v1(f"old-{state}-0001", state)
    before = db.state()

    downgrade(db.settings, DATABASE, "0007")

    after = db.state()
    assert after["revision"] == [("0007",)]
    assert (after["reservations"], after["ledger"]) == (before["reservations"], before["ledger"])
    # Fully validated v1-only check: the constraint 0007 itself creates.
    assert db.format_check() == (True, "CHECK ((request_fingerprint ~ '^v1:[0-9a-f]{64}$'::text))")
    assert [c for c in after["constraints"] if c[0] != "reservation_fingerprint_format"] == [
        c for c in before["constraints"] if c[0] != "reservation_fingerprint_format"]
    # At 0007 the open rows close normally and version 2 is not accepted.
    with db.owner.begin() as conn:
        conn.execute(text(
            "UPDATE budget_reservations SET status = 'released', resolution_reason = 'x',"
            " closed_at = now() WHERE operation_key = 'old-reserved-0001'"))
        conn.execute(text(
            "UPDATE budget_reservations SET status = 'settled', actual_amount = 1, closed_at = now()"
            " WHERE operation_key IN ('old-dispatched-0001', 'old-unresolved-0001')"))
    with pytest.raises(IntegrityError):
        db.v1("too-new-0001", "reserved", fingerprint="v2:" + "b" * 64)
    db.v1("still-old-0001", "reserved")
    at_0007 = db.state()["reservations"]

    upgrade(db.settings, DATABASE, "head")
    assert db.state()["revision"] == [(HEAD,)] and db.state()["reservations"] == at_0007
    assert db.format_check() == before["constraints"][[c[0] for c in before["constraints"]].index(
        "reservation_fingerprint_format")][1:]
    db.v2("after-reupgrade-0001", "settled")


def test_downgrade_without_reservations_works_and_upgrades_again(db):
    downgrade(db.settings, DATABASE, "0007")
    assert db.state()["revision"] == [("0007",)]
    assert db.format_check() == (True, "CHECK ((request_fingerprint ~ '^v1:[0-9a-f]{64}$'::text))")
    upgrade(db.settings, DATABASE, "head")
    assert db.state()["revision"] == [(HEAD,)]
    db.v2("fresh-0001", "reserved")


# --- the check and the change cannot be separated ---------------------------

def _params(db, key):
    return {"o": db.org, "b": db.budget, "k": key, "f": "v2:" + "c" * 64, "s": "reserved",
            "d": False, "a": None, "r": None, "c": False}


@pytest.mark.parametrize("insert_commits", [True, False])
def test_downgrade_waits_for_a_reservation_being_inserted(db, insert_commits):
    outcome: dict = {}

    def run_downgrade():
        try:
            downgrade(db.settings, DATABASE, "0007")
            outcome["result"] = "done"
        except psycopg.errors.ObjectNotInPrerequisiteState:
            outcome["result"] = "refused"
        except Exception as error:  # noqa: BLE001
            outcome["result"] = repr(error)

    with db.owner.connect() as inserting:
        transaction = inserting.begin()
        inserting.execute(text(_V1_ROW), _params(db, "in-flight-0001"))  # not committed yet
        thread = threading.Thread(target=run_downgrade)
        thread.start()
        time.sleep(1.0)
        # The downgrade cannot have looked at the table yet: it is waiting.
        assert thread.is_alive() and outcome == {}
        transaction.commit() if insert_commits else transaction.rollback()
    thread.join(timeout=30)
    assert not thread.is_alive()

    if insert_commits:  # the row exists: refused, nothing changed
        assert outcome == {"result": "refused"} and db.state()["revision"] == [(HEAD,)]
        assert db.scalar("SELECT count(*) FROM budget_reservations") == 1
    else:  # the row never existed: the downgrade went through
        assert outcome == {"result": "done"} and db.state()["revision"] == [("0007",)]


def test_no_v2_reservation_can_slip_in_while_the_downgrade_runs(db):
    """Run the migration's own downgrade statements in an open transaction and
    try to insert a v2 reservation before it commits."""
    spec = importlib.util.spec_from_file_location(
        "migration_0008", MIGRATIONS_DIR / "versions" / "0008_fingerprint_v2.py")
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    outcome: dict = {}
    # This test applies the 0008 downgrade script by hand, so the database
    # must really be at 0008 first (later migrations moved the head).
    downgrade(db.settings, DATABASE, "0008")

    def insert_v2():
        try:
            with db.owner.begin() as conn:
                conn.execute(text(_V1_ROW), _params(db, "racing-0001"))
            outcome["result"] = "inserted"
        except IntegrityError as error:
            outcome["result"] = "check_violation" if "reservation_fingerprint_format" in str(error) else repr(error)

    with db.owner.connect() as migrating:
        transaction = migrating.begin()
        migrating.connection.driver_connection.execute(migration.DOWNGRADE)  # check passed, lock held
        thread = threading.Thread(target=insert_v2)
        thread.start()
        time.sleep(1.0)
        assert thread.is_alive() and outcome == {}  # blocked behind the downgrade
        migrating.execute(text("UPDATE alembic_version SET version_num = '0007'"))
        transaction.commit()
    thread.join(timeout=30)
    # It was decided against the 0007 schema, never against a half-way state.
    assert outcome == {"result": "check_violation"}
    assert db.scalar("SELECT count(*) FROM budget_reservations") == 0


def test_downgrade_gives_up_cleanly_when_the_table_stays_busy(db):
    """Lock timeout: nothing changes and the error is not a refusal."""
    with db.owner.connect() as busy:
        transaction = busy.begin()
        busy.execute(text("LOCK TABLE budget_reservations IN ROW EXCLUSIVE MODE"))
        before = db.state()
        started = time.monotonic()
        with pytest.raises(psycopg.errors.LockNotAvailable):
            downgrade(db.settings, DATABASE, "0007")
        assert 8 < time.monotonic() - started < 25
        transaction.rollback()
    assert db.state() == before


def test_command_line_downgrade_needs_an_explicit_revision(db, monkeypatch, capsys):
    from glowlabs.db import migrate

    monkeypatch.setattr(migrate, "get_settings", lambda: db.settings)
    row = db.v2("cli-0001", "reserved")
    monkeypatch.setattr("sys.argv", ["migrate", "--database", DATABASE, "--downgrade", "0007"])
    with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        migrate.main()
    assert db.state()["revision"] == [(HEAD,)] and db.status(row["id"]) == "reserved"

    db.reset()
    migrate.main()
    assert db.state()["revision"] == [("0007",)]
    assert "was downgraded to 0007" in capsys.readouterr().out
    monkeypatch.setattr("sys.argv", ["migrate", "--database", DATABASE])  # the default never downgrades
    migrate.main()
    assert db.state()["revision"] == [(HEAD,)]
