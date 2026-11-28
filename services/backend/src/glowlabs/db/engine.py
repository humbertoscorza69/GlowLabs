"""Engines per database role and the tenant-context transaction helper.

Tenant context lives in transaction-local settings (``set_config(..., true)``),
so it can never leak to the next user of a pooled connection: it disappears at
COMMIT/ROLLBACK. With no context set, RLS policies match no rows.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import Connection, Engine, create_engine, text

from glowlabs.config import Settings


def make_engine(settings: Settings, role: str, database: str | None = None) -> Engine:
    return create_engine(
        settings.db_url(role, database),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
    )


def set_context(conn: Connection, *, user_id: UUID | None = None, org_id: UUID | None = None) -> None:
    """Set the transaction-local identity used by RLS policies."""
    conn.execute(
        text(
            "SELECT set_config('app.user_id', :u, true), set_config('app.org_id', :o, true)"
        ),
        {"u": str(user_id) if user_id else "", "o": str(org_id) if org_id else ""},
    )


@contextmanager
def tenant_tx(
    engine: Engine, *, user_id: UUID | None = None, org_id: UUID | None = None
) -> Iterator[Connection]:
    """One transaction scoped to a user and/or organization."""
    with engine.begin() as conn:
        set_context(conn, user_id=user_id, org_id=org_id)
        yield conn
