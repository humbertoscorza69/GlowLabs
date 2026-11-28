"""Run Alembic migrations as the schema-owner role.

    python -m glowlabs.db.migrate [--database NAME] [--revision head]
"""

from __future__ import annotations

import argparse
from pathlib import Path

from alembic import command
from alembic.config import Config

from glowlabs.config import Settings, get_settings

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "migrations"


def alembic_config(settings: Settings, database: str | None = None) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.attributes["url"] = settings.db_url("migrator", database)
    return cfg


def upgrade(settings: Settings, database: str | None = None, revision: str = "head") -> None:
    command.upgrade(alembic_config(settings, database), revision)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default=None)
    parser.add_argument("--revision", default="head")
    args = parser.parse_args()
    settings = get_settings()
    upgrade(settings, args.database, args.revision)
    print(f"Database '{args.database or settings.db_name}' is at revision {args.revision}.")


if __name__ == "__main__":
    main()
