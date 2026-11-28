"""Alembic environment. Migrations are explicit SQL; there is no autogenerate."""

from alembic import context
from sqlalchemy import create_engine

from glowlabs.config import get_settings

config = context.config


def run_migrations() -> None:
    url = config.attributes.get("url") or get_settings().db_url("migrator")
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations()
