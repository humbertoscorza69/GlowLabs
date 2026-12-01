"""Schema compatibility check (F1-01): compatible, outdated, unexpected and
unavailable databases; the API and the worker refuse to start on a mismatch;
the check never changes anything. Own disposable database."""

import os
import socket
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, text

from glowlabs.config import Settings
from glowlabs.db import schema_check
from glowlabs.db.migrate import upgrade
from glowlabs.db.provision import provision

DATABASE = "glowlabs_test_schema_check"


@pytest.fixture(scope="module")
def scratch(settings):
    """A database this module may leave at any revision."""
    provision(settings, DATABASE, drop=True)
    owner = create_engine(settings.db_url("migrator", DATABASE))
    yield owner
    owner.dispose()
    admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{DATABASE}" WITH (FORCE)'))
    admin.dispose()


def _revisions(owner) -> list[str]:
    with owner.connect() as conn:
        return list(conn.execute(text("SELECT version_num FROM alembic_version ORDER BY 1")).scalars())


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _run(module: str, *args: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", module, *args], capture_output=True, text=True, timeout=60,
        env={**os.environ, **env},
    )


def test_database_at_head_is_compatible_for_both_runtime_roles(settings, database):
    head = schema_check.expected_revision(settings)
    for role in ("app", "worker"):
        state = schema_check.check(settings, database, role)
        assert (state.status, state.found, state.expected) == ("compatible", head, head)
        assert state.ok and "scripts\\" not in state.message()


def test_only_runtime_roles_are_used(settings, database):
    for role in ("migrator", "admin"):
        with pytest.raises(ValueError):
            schema_check.check(settings, database, role)


def test_outdated_unexpected_and_empty_states(settings, scratch):
    head = schema_check.expected_revision(settings)

    # Provisioned but never migrated: nothing to read.
    empty = schema_check.check(settings, DATABASE)
    assert (empty.status, empty.found) == ("outdated", None)

    # Revision 0008 (the application databases before this change): the
    # runtime role cannot read the revision, which itself means "too old".
    upgrade(settings, DATABASE, "0008")
    old = schema_check.check(settings, DATABASE)
    assert (old.status, old.found) == ("outdated", None)
    assert "scripts\\backup.ps1" in old.message() and "scripts\\migrate.ps1" in old.message()
    assert _revisions(scratch) == ["0008"]  # the check migrated nothing

    # A readable but older revision of this code's own history.
    upgrade(settings, DATABASE, "0009")
    if head != "0009":
        behind = schema_check.check(settings, DATABASE)
        assert (behind.status, behind.found) == ("outdated", "0009")
        assert f"needs {head}" in behind.message()
        assert _revisions(scratch) == ["0009"]

    upgrade(settings, DATABASE, "head")
    assert schema_check.check(settings, DATABASE).status == "compatible"

    # A revision this code has never heard of (database written by newer code).
    with scratch.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num = '9999'"))
    unknown = schema_check.check(settings, DATABASE)
    assert (unknown.status, unknown.found) == ("unexpected", "9999")
    assert "Do not migrate" in unknown.message() and "scripts\\restore.ps1" in unknown.message()

    # Two revision rows.
    with scratch.begin() as conn:
        conn.execute(text("INSERT INTO alembic_version VALUES (:h)"), {"h": head})
    double = schema_check.check(settings, DATABASE)
    assert double.status == "unexpected" and "2 schema revisions" in double.detail
    assert _revisions(scratch) == sorted(["9999", head])  # still untouched

    # No revision row at all.
    with scratch.begin() as conn:
        conn.execute(text("DELETE FROM alembic_version"))
    assert schema_check.check(settings, DATABASE).status == "outdated"
    with scratch.begin() as conn:
        conn.execute(text("INSERT INTO alembic_version VALUES ('9999')"))


def test_unavailable_database(settings):
    closed = Settings(**{**settings.model_dump(), "db_port": _free_port()})
    state = schema_check.check(closed, "glowlabs_test")
    assert state.status == "unavailable" and "scripts\\db.ps1 start" in state.message()
    missing = schema_check.check(settings, "glowlabs_no_such_database")
    assert missing.status == "unavailable"
    wrong = Settings(**{**settings.model_dump(), "db_app_password": "not-the-password"})
    denied = schema_check.check(wrong, "glowlabs_test")
    assert denied.status == "unavailable" and "not-the-password" not in denied.message()


def test_command_line_exit_codes(settings, database, scratch):
    """Depends on the state left by the test above: ``scratch`` holds '9999'."""
    ok = _run("glowlabs.db.schema_check", "--database", database)
    assert ok.returncode == 0 and "compatible" in ok.stdout
    unexpected = _run("glowlabs.db.schema_check", "--database", DATABASE)
    assert unexpected.returncode == 4 and "unexpected" in unexpected.stderr
    unavailable = _run("glowlabs.db.schema_check", "--database", "glowlabs_no_such_database")
    assert unavailable.returncode == 5


@pytest.mark.parametrize("module", ["glowlabs.api.app", "glowlabs.worker.main"])
def test_api_and_worker_refuse_to_start_on_an_incompatible_schema(settings, scratch, module):
    with scratch.begin() as conn:
        conn.execute(text("DELETE FROM alembic_version"))
        conn.execute(text("INSERT INTO alembic_version VALUES ('0009')"))
    head = schema_check.expected_revision(settings)
    if head == "0009":
        with scratch.begin() as conn:
            conn.execute(text("UPDATE alembic_version SET version_num = '9999'"))
    port = _free_port()
    result = _run(module, GLOWLABS_DB_NAME=DATABASE, GLOWLABS_API_PORT=str(port))
    assert result.returncode in (3, 4), result.stderr[-500:]
    assert "Schema check:" in result.stderr
    assert "Nothing was migrated" in result.stderr or "Do not migrate" in result.stderr
    with socket.socket() as sock:  # the API never opened its port
        assert sock.connect_ex(("127.0.0.1", port)) != 0
    assert len(_revisions(scratch)) == 1
