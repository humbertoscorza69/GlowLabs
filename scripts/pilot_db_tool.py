"""Helper of scripts\\pilot_db.ps1: seed and verify the disposable pilot database.

    python scripts/pilot_db_tool.py seed --database glowlabs_pilot [--rotate]
    python scripts/pilot_db_tool.py revision --database glowlabs_pilot

Only databases whose name starts with ``glowlabs_pilot`` are accepted.

``seed`` reuses the project's own seeding code (``glowlabs.seed``) with a
one-organization fixture: one organization, one owner member, one brand. The
password is generated here and written only to ``.local/pilot/credentials.json``
(git-ignored); it is never printed. An existing file keeps its password unless
``--rotate`` is given.

``revision`` reads the schema revision as the schema-owner role, compares it
with the head of this code's migrations, prints both, and records them in
``.local/pilot/pilot.json`` for the smoke test's report.
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path

from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from glowlabs import seed as project_seed
from glowlabs.config import REPO_ROOT, get_settings
from glowlabs.db.migrate import alembic_config

PILOT_DIR = REPO_ROOT / ".local" / "pilot"
CREDENTIALS = PILOT_DIR / "credentials.json"
INFO = PILOT_DIR / "pilot.json"
EMAIL = "pilot-owner@glowlabs.test"  # reserved TLD (RFC 2606)
ORG_SLUG, BRAND_SLUG = "pilot-studio", "pilot-brand"

FIXTURE = {
    "name": "Pilot Studio",
    "slug": ORG_SLUG,
    "users": [(EMAIL, "Pilot Owner", "owner")],
    "brands": [{
        "name": "Pilot Brand", "slug": BRAND_SLUG, "industry": None, "description": None,
        "audience": None, "primary_locale": "es", "website_url": None, "instagram_handle": None,
    }],
}


def _guard(database: str) -> str:
    if not re.fullmatch(r"glowlabs_pilot[a-z0-9_]{0,40}", database):
        sys.exit(f"Refusing: '{database}' is not a pilot database name (glowlabs_pilot...).")
    return database


def _existing_password() -> str | None:
    try:
        value = json.loads(CREDENTIALS.read_text(encoding="utf-8")).get("password")
    except (OSError, ValueError):
        return None
    return value if isinstance(value, str) and len(value) >= 24 else None


def seed(database: str, rotate: bool) -> None:
    settings = get_settings()
    if settings.db_name != database:
        sys.exit("Refusing: GLOWLABS_DB_NAME of this process does not match --database.")
    password = None if rotate else _existing_password()
    password = password or secrets.token_urlsafe(24)
    PILOT_DIR.mkdir(parents=True, exist_ok=True)
    CREDENTIALS.write_text(json.dumps({
        "email": EMAIL, "password": password, "organization_slug": ORG_SLUG, "brand_slug": BRAND_SLUG,
        "database": database,
    }, indent=2) + "\n", encoding="utf-8")
    # The project's seeding code, with this fixture instead of the demo's.
    project_seed.FIXTURES = [FIXTURE]
    ids = project_seed.run(settings, database, password)
    print(f"Seeded: organization {ORG_SLUG}, owner {EMAIL}, brand {BRAND_SLUG}.")
    print(f"Password: written to {CREDENTIALS} (not printed).")
    assert len(ids["brands"]) == 1


def revision(database: str) -> int:
    settings = get_settings()
    if settings.db_name != database:
        sys.exit("Refusing: GLOWLABS_DB_NAME of this process does not match --database.")
    head = ScriptDirectory.from_config(alembic_config(settings, database)).get_current_head()
    engine = create_engine(settings.db_url("migrator", database))
    try:
        with engine.connect() as conn:
            rows = [r[0] for r in conn.execute(text("SELECT version_num FROM alembic_version"))]
    finally:
        engine.dispose()
    current = rows[0] if len(rows) == 1 else None
    print(f"Database {database}: schema revision {current}, head of this code {head}.")
    PILOT_DIR.mkdir(parents=True, exist_ok=True)
    INFO.write_text(json.dumps({
        "database": database, "schema_revision": current, "code_head": head,
        "checked_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }, indent=2) + "\n", encoding="utf-8")
    return 0 if current is not None and current == head else 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("seed")
    one.add_argument("--database", required=True)
    one.add_argument("--rotate", action="store_true", help="generate a new password")
    two = sub.add_parser("revision")
    two.add_argument("--database", required=True)
    args = parser.parse_args()
    database = _guard(args.database)
    if args.command == "seed":
        seed(database, args.rotate)
    else:
        sys.exit(revision(database))


if __name__ == "__main__":
    main()
