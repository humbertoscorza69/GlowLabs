"""Budget reservations: accept request fingerprints of version 2.

Review finding FND-R2a (docs/reviews/2026-11-30-foundation-followup.md).
Version 1 canonicalized Decimal values through the active decimal context;
version 2 is exact (glowlabs/budgets/fingerprint.py, docs/budgets.md).

Only the format check changes. No row is touched: stored ``v1`` fingerprints
stay as they are (they are immutable) and keep their provider identity. The
application writes ``v2`` only and compares a stored ``v1`` value in its own
version, or refuses the key when that cannot be done safely.

Revision ID: 0008
Revises: 0007
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE budget_reservations
  DROP CONSTRAINT reservation_fingerprint_format,
  ADD CONSTRAINT reservation_fingerprint_format CHECK (
    request_fingerprint ~ '^v[12]:[0-9a-f]{64}$');
"""

# Rows written as v2 are kept: the v1-only check is restored for new rows
# (which is what revision 0007's code writes) without validating old ones.
DOWNGRADE = r"""
ALTER TABLE budget_reservations
  DROP CONSTRAINT reservation_fingerprint_format,
  ADD CONSTRAINT reservation_fingerprint_format CHECK (
    request_fingerprint ~ '^v1:[0-9a-f]{64}$') NOT VALID;
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
