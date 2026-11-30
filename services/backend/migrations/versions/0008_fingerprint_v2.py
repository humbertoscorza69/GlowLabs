"""Budget reservations: accept request fingerprints of version 2.

Review finding FND-R2a (docs/reviews/2026-11-30-foundation-followup.md).
Version 1 canonicalized Decimal values through the active decimal context;
version 2 is exact (glowlabs/budgets/fingerprint.py, docs/budgets.md).

Only the format check changes. No row is touched: stored ``v1`` fingerprints
stay as they are (they are immutable) and keep their provider identity. The
application writes ``v2`` only and compares a stored ``v1`` value in its own
version, or refuses the key when that cannot be done safely.

Downgrade (review finding FND-R2b, docs/reviews/2026-11-30-fingerprint-v2.md).
Revision 0007 cannot hold a ``v2`` fingerprint: its check constraint is
evaluated on every later UPDATE of a row, so a ``v2`` reservation could never
be released, settled or marked for reconciliation there, and a job holding
one could not finish. The downgrade therefore refuses to run while any
reservation carries a fingerprint that 0007 does not accept, in any state
(final rows included: 0007 with such a row is not a valid 0007 schema). It
changes nothing in that case: Alembic runs the whole downgrade in one
transaction, so the revision, the constraint and every row stay as they were.
It never deletes or rewrites a reservation to make itself possible.

The check and the constraint change cannot be separated by a concurrent
insert: the table is locked in ACCESS EXCLUSIVE mode first and stays locked
until the transaction ends. If the lock cannot be taken within ten seconds
(the application is busy on the table) the downgrade fails, again without
changing anything; stop the application and repeat.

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

DOWNGRADE = r"""
SET LOCAL lock_timeout = '10s';
LOCK TABLE budget_reservations IN ACCESS EXCLUSIVE MODE;
DO $$
DECLARE
  v_blocking bigint;
  v_open     bigint;
BEGIN
  SELECT count(*), count(*) FILTER (WHERE status IN ('reserved', 'reconciliation_required'))
    INTO v_blocking, v_open
    FROM budget_reservations
   WHERE request_fingerprint IS NOT NULL
     AND request_fingerprint !~ '^v1:[0-9a-f]{64}$';
  IF v_blocking > 0 THEN
    RAISE EXCEPTION
      'downgrade to 0007 refused: % budget reservation(s) carry a version 2 request fingerprint (% still open)',
      v_blocking, v_open
      USING ERRCODE = 'object_not_in_prerequisite_state',
            DETAIL = 'Revision 0007 accepts version 1 fingerprints only and would reject every later '
                     'update of these rows, so they could never be closed. Nothing was changed.',
            HINT = 'Keep the database at revision 0008 and run application code that supports it. '
                   'Closing or reconciling the reservations does not make a downgrade possible. '
                   'See docs/budgets.md, "Rolling back migration 0008".';
  END IF;
END
$$;
-- Every remaining fingerprint is v1 or absent, so the v1-only check is
-- installed fully validated: the result is exactly the schema of 0007.
ALTER TABLE budget_reservations
  DROP CONSTRAINT reservation_fingerprint_format,
  ADD CONSTRAINT reservation_fingerprint_format CHECK (
    request_fingerprint ~ '^v1:[0-9a-f]{64}$');
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
