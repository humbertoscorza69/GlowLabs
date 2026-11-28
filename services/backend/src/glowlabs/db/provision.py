"""Provision database roles and the application database.

Runs as the cluster superuser (the only step that does). Idempotent. Role
passwords come from the environment, so they are not part of any migration.

    python -m glowlabs.db.provision [--database NAME] [--drop]
"""

from __future__ import annotations

import argparse

from psycopg import sql
from sqlalchemy import create_engine, text

from glowlabs.config import Settings, get_settings

# name -> attributes. None of the runtime roles can bypass RLS or own tables.
ROLES = {
    "glowlabs_migrator": "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS",
    "glowlabs_app": "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS",
    "glowlabs_worker": "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS",
}


def _render(statement: sql.Composable, raw_conn) -> str:
    return statement.as_string(raw_conn)


def provision(settings: Settings, database: str, drop: bool = False) -> None:
    passwords = {
        "glowlabs_migrator": settings.db_migrator_password,
        "glowlabs_app": settings.db_app_password,
        "glowlabs_worker": settings.db_worker_password,
    }
    missing = [name for name, pw in passwords.items() if not pw or pw == "CHANGE_ME"]
    if missing:
        raise SystemExit(f"Missing passwords in .env for: {', '.join(missing)}")

    engine = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        raw = conn.connection.driver_connection
        for role, attrs in ROLES.items():
            exists = conn.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}
            ).scalar()
            verb = "ALTER" if exists else "CREATE"
            stmt = sql.SQL(f"{verb} ROLE {{}} WITH {attrs} PASSWORD {{}}").format(
                sql.Identifier(role), sql.Literal(passwords[role])
            )
            conn.exec_driver_sql(_render(stmt, raw))

        db_ident = sql.Identifier(database)
        if drop:
            conn.exec_driver_sql(
                _render(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(db_ident), raw)
            )
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": database}
        ).scalar()
        if not exists:
            conn.exec_driver_sql(
                _render(
                    sql.SQL(
                        "CREATE DATABASE {} OWNER glowlabs_migrator ENCODING 'UTF8' TEMPLATE template0"
                    ).format(db_ident),
                    raw,
                )
            )
        # Only the three GlowLabs roles may connect.
        conn.exec_driver_sql(
            _render(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(db_ident), raw)
        )
        conn.exec_driver_sql(
            _render(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO glowlabs_app, glowlabs_worker").format(
                    db_ident
                ),
                raw,
            )
        )
    engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default=None)
    parser.add_argument("--drop", action="store_true", help="drop and recreate the database")
    args = parser.parse_args()
    settings = get_settings()
    database = args.database or settings.db_name
    provision(settings, database, drop=args.drop)
    print(f"Provisioned roles and database '{database}'.")


if __name__ == "__main__":
    main()
