"""Let the runtime roles read the schema revision (and nothing else new).

The API and the worker check at startup that the database is at the revision
their code needs (``glowlabs.db.schema_check``). They run as the restricted
roles, never as the schema owner, so those roles need SELECT on Alembic's
one-row version table. No data is changed.

Revision ID: 0009
Revises: 0008
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

UPGRADE = r"""
GRANT SELECT ON alembic_version TO glowlabs_app, glowlabs_worker;
"""

DOWNGRADE = r"""
REVOKE SELECT ON alembic_version FROM glowlabs_app, glowlabs_worker;
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
