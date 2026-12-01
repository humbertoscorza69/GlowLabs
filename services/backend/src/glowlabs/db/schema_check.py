"""Is the database at the schema revision this code needs?

    python -m glowlabs.db.schema_check [--database NAME] [--role app|worker]

Read-only: it never migrates, seeds or creates anything, and it connects as a
restricted runtime role, not as the schema owner. Exit code 0 means compatible;
3 outdated, 4 unexpected, 5 unavailable. The API and the worker call
``require_compatible`` before they start serving, so neither can run against a
schema it does not understand.

States:
  compatible   the database is at the newest revision this code contains
  outdated     an older revision of this code's history, or a database the
               runtime role cannot read the revision from (older than 0009, or
               never migrated)
  unexpected   a revision this code does not know (written by newer or other
               code), or more than one revision row
  unavailable  no answer from the database (stopped, wrong engine, port, name
               or password)
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass

from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, OperationalError

from glowlabs.config import Settings, get_settings
from glowlabs.db.migrate import alembic_config

COMPATIBLE, OUTDATED, UNEXPECTED, UNAVAILABLE = "compatible", "outdated", "unexpected", "unavailable"
EXIT_CODES = {COMPATIBLE: 0, OUTDATED: 3, UNEXPECTED: 4, UNAVAILABLE: 5}

# insufficient_privilege, undefined_table: the database exists and answers, but
# holds no revision this role may read.
_NOT_READABLE = {"42501", "42P01"}

_RECOVERY = {
    OUTDATED: (
        "Stop the application (scripts\\stop.ps1 -KeepDatabase), take a backup"
        " (scripts\\backup.ps1), apply the migrations (scripts\\migrate.ps1) and start"
        " again. Nothing was migrated automatically."
    ),
    UNEXPECTED: (
        "Do not migrate. This database was changed by newer or different code: run the"
        " code version that matches it, or restore a backup into a new database"
        " (scripts\\restore.ps1) and point GLOWLABS_DB_NAME at it."
    ),
    UNAVAILABLE: (
        "Start the database (scripts\\db.ps1 start) and check GLOWLABS_DB_ENGINE,"
        " GLOWLABS_DB_HOST, GLOWLABS_DB_PORT and GLOWLABS_DB_NAME in .env"
        " (scripts\\doctor.ps1 shows the configuration)."
    ),
}


@dataclass(frozen=True)
class SchemaState:
    status: str
    database: str
    expected: str
    found: str | None
    detail: str

    @property
    def ok(self) -> bool:
        return self.status == COMPATIBLE

    def message(self) -> str:
        line = f"Schema check: {self.status}. Database '{self.database}': {self.detail}"
        return line if self.ok else f"{line}\n{_RECOVERY[self.status]}"


def _scripts(settings: Settings) -> ScriptDirectory:
    return ScriptDirectory.from_config(alembic_config(settings))


def expected_revision(settings: Settings) -> str:
    head = _scripts(settings).get_current_head()
    if head is None:
        raise RuntimeError("no migration scripts found")
    return head


def check(settings: Settings, database: str | None = None, role: str = "app") -> SchemaState:
    if role not in ("app", "worker"):
        raise ValueError("the schema check runs as a runtime role only")
    name = database or settings.db_name
    scripts = _scripts(settings)
    expected = scripts.get_current_head() or ""
    known = {script.revision for script in scripts.walk_revisions()}

    def state(status: str, found: str | None, detail: str) -> SchemaState:
        return SchemaState(status, name, expected, found, detail)

    engine = create_engine(settings.db_url(role, name), connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            found = list(conn.execute(text("SELECT version_num FROM alembic_version")).scalars())
    except OperationalError as exc:
        reason = str(getattr(exc, "orig", exc)).strip().splitlines()[0] if str(exc) else "no answer"
        return state(UNAVAILABLE, None, f"cannot connect ({reason}).")
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) in _NOT_READABLE:
            return state(OUTDATED, None,
                         f"its schema revision cannot be read by the application role; it is"
                         f" older than revision 0009 or was never migrated (this code needs {expected}).")
        raise
    finally:
        engine.dispose()

    if len(found) > 1:
        return state(UNEXPECTED, ", ".join(sorted(found)),
                     f"holds {len(found)} schema revisions ({', '.join(sorted(found))}); expected only {expected}.")
    if not found:
        return state(OUTDATED, None, f"holds no schema revision (this code needs {expected}).")
    revision = found[0]
    if revision == expected:
        return state(COMPATIBLE, revision, f"schema revision {revision}, as this code expects.")
    if revision in known:
        return state(OUTDATED, revision, f"schema revision {revision}, but this code needs {expected}.")
    return state(UNEXPECTED, revision,
                 f"schema revision {revision} is not known to this code (newest known: {expected}).")


def require_compatible(settings: Settings, role: str = "app") -> None:
    """Stop the process with the diagnostic unless the schema is compatible."""
    result = check(settings, role=role)
    if not result.ok:
        print(result.message(), file=sys.stderr, flush=True)
        raise SystemExit(EXIT_CODES[result.status])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--database", default=None)
    parser.add_argument("--role", default="app", choices=("app", "worker"))
    args = parser.parse_args()
    result = check(get_settings(), args.database, args.role)
    print(result.message(), file=sys.stdout if result.ok else sys.stderr)
    raise SystemExit(EXIT_CODES[result.status])


if __name__ == "__main__":
    main()
