"""Job input, a second job kind and the requested model (F2-01, offline slice).

Additive. Existing rows are not rewritten in any meaningful way: every job
gets the empty input ``{}`` and every usage row a NULL ``requested_model``
(nobody asked for a model before this revision, so NULL is the fact).

* ``jobs.kind`` may also be ``structured_summary`` (the synthetic job kind
  run by the deterministic fake provider).
* ``jobs.input``: the validated, per-kind request document. Always a JSON
  object, at most 8 KiB as text.
* ``usage_events.requested_model``: the model the caller asked for, per
  attempt. ``usage_events.model`` keeps its meaning and is the model the
  provider *reported*. Neither is derived from the other.

Downgrade (ADR-021): refused, changing nothing, while a job of the new kind,
a non-empty job input or a non-NULL requested model exists: at 0011 those
facts could not be stored and would be lost. Otherwise it restores the 0011
schema exactly.

Revision ID: 0012
Revises: 0011
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check
  CHECK (kind IN ('brand_snapshot', 'structured_summary'));
ALTER TABLE jobs ADD COLUMN input jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE jobs ADD CONSTRAINT jobs_input_object
  CHECK (jsonb_typeof(input) = 'object' AND octet_length(input::text) <= 8192);

ALTER TABLE usage_events ADD COLUMN requested_model text;
ALTER TABLE usage_events ADD CONSTRAINT usage_requested_model_length
  CHECK (requested_model IS NULL OR length(requested_model) BETWEEN 1 AND 120);
"""

DOWNGRADE = r"""
SET LOCAL lock_timeout = '10s';
LOCK TABLE jobs, usage_events IN ACCESS EXCLUSIVE MODE;
DO $$
DECLARE
  v_kinds  bigint;
  v_inputs bigint;
  v_models bigint;
BEGIN
  SELECT count(*) INTO v_kinds FROM jobs WHERE kind <> 'brand_snapshot';
  SELECT count(*) INTO v_inputs FROM jobs WHERE input <> '{}'::jsonb;
  SELECT count(*) INTO v_models FROM usage_events WHERE requested_model IS NOT NULL;
  IF v_kinds > 0 OR v_inputs > 0 OR v_models > 0 THEN
    RAISE EXCEPTION 'downgrade to 0011 refused: % job(s) of a newer kind, % job input(s) and % requested model(s) exist',
      v_kinds, v_inputs, v_models
      USING HINT = 'Restore a backup taken before 0012 instead; see docs/providers.md.';
  END IF;
END;
$$;

ALTER TABLE usage_events DROP CONSTRAINT usage_requested_model_length;
ALTER TABLE usage_events DROP COLUMN requested_model;
ALTER TABLE jobs DROP CONSTRAINT jobs_input_object;
ALTER TABLE jobs DROP COLUMN input;
ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check CHECK (kind IN ('brand_snapshot'));
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
