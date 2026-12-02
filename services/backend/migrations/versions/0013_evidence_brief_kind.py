"""A third job kind: ``evidence_brief`` (offline Evidence -> Brief slice).

Additive: only the list of allowed ``jobs.kind`` values grows. No column, no
row and no other constraint changes. The brief's input (goal reference and
snapshot, evidence set name) lives in the existing ``jobs.input`` and its
result in the existing ``job_results``.

Downgrade (ADR-021): refused, changing nothing, while a job of the new kind
exists: at 0012 that kind could not be stored. Otherwise it restores the 0012
constraint exactly.

Revision ID: 0013
Revises: 0012
"""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check
  CHECK (kind IN ('brand_snapshot', 'structured_summary', 'evidence_brief'));
"""

DOWNGRADE = r"""
SET LOCAL lock_timeout = '10s';
LOCK TABLE jobs IN ACCESS EXCLUSIVE MODE;
DO $$
DECLARE
  v_kinds bigint;
BEGIN
  SELECT count(*) INTO v_kinds FROM jobs WHERE kind = 'evidence_brief';
  IF v_kinds > 0 THEN
    RAISE EXCEPTION 'downgrade to 0012 refused: % brief job(s) exist', v_kinds
      USING HINT = 'Restore a backup taken before 0013 instead; see docs/briefs.md.';
  END IF;
END;
$$;

ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check
  CHECK (kind IN ('brand_snapshot', 'structured_summary'));
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
