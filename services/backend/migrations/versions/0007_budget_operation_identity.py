"""Budget reservations: provider operation identity and request fingerprint.

Review findings FND-R1 and FND-R2 (docs/reviews/2026-11-30-foundation.md).
Semantics: docs/budgets.md, "Operation identity".

- ``provider_operation_id``: the only identity ever sent to a provider for
  this reservation (execution and lookup). Assigned by the database from the
  reservation's own UUID, so it is unique across tenants and stable for every
  retry. The caller's ``operation_key`` never leaves the system.
- ``request_fingerprint``: versioned SHA-256 of the canonical semantic request
  (operation type and version, financial terms, request inputs). The raw
  request is not stored.

Compatibility: reservations created before this revision keep the identity
they could have been sent with (the raw ``operation_key``), marked
``legacy_operation_key``, and have no fingerprint. Nothing is rewritten.
The application never executes, looks up or replays a legacy reservation;
it stays for the job-end trigger, the expiry sweep or manual reconciliation.

Revision ID: 0007
Revises: 0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

_GUARD_HEAD = r"""
CREATE OR REPLACE FUNCTION budget_reservation_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status IN ('settled', 'released') THEN
    RAISE EXCEPTION 'budget reservation % is final (%)', OLD.id, OLD.status
      USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.amount_reserved IS DISTINCT FROM OLD.amount_reserved
     OR NEW.currency IS DISTINCT FROM OLD.currency
     OR NEW.budget_id IS DISTINCT FROM OLD.budget_id
     OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
     OR NEW.operation_key IS DISTINCT FROM OLD.operation_key
     OR NEW.job_id IS DISTINCT FROM OLD.job_id"""

_GUARD_TAIL = r""" THEN
    RAISE EXCEPTION 'immutable column of budget reservation % changed', OLD.id
      USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.dispatched_at IS NOT NULL AND NEW.dispatched_at IS DISTINCT FROM OLD.dispatched_at THEN
    RAISE EXCEPTION 'dispatch marker of budget reservation % cannot be changed', OLD.id
      USING ERRCODE = 'check_violation';
  END IF;
  NEW.updated_at := clock_timestamp();
  RETURN NEW;
END;
$$;
"""

_NEW_IMMUTABLE = r"""
     OR NEW.id IS DISTINCT FROM OLD.id
     OR NEW.request_hash IS DISTINCT FROM OLD.request_hash
     OR NEW.provider_identity_scheme IS DISTINCT FROM OLD.provider_identity_scheme
     OR NEW.provider_operation_id IS DISTINCT FROM OLD.provider_operation_id
     OR NEW.request_fingerprint IS DISTINCT FROM OLD.request_fingerprint"""

UPGRADE = r"""
ALTER TABLE budget_reservations
  ADD COLUMN provider_identity_scheme text,
  ADD COLUMN provider_operation_id    text,
  -- NULL only for reservations created before this revision.
  ADD COLUMN request_fingerprint      text;

-- Existing rows: record the identity they may already have been sent with.
-- The guard would reject touching final rows, so it is off for this statement
-- only; no column that existed before is changed.
ALTER TABLE budget_reservations DISABLE TRIGGER budget_reservation_guard;
UPDATE budget_reservations
   SET provider_identity_scheme = 'legacy_operation_key',
       provider_operation_id = operation_key;
ALTER TABLE budget_reservations ENABLE TRIGGER budget_reservation_guard;

ALTER TABLE budget_reservations
  ALTER COLUMN provider_identity_scheme SET NOT NULL,
  ALTER COLUMN provider_operation_id SET NOT NULL,
  ADD CONSTRAINT reservation_identity_scheme CHECK (
    provider_identity_scheme IN ('reservation_v1', 'legacy_operation_key')),
  ADD CONSTRAINT reservation_identity_v1 CHECK (
    provider_identity_scheme <> 'reservation_v1'
    OR (provider_operation_id = 'glr1-' || id::text AND request_fingerprint IS NOT NULL)),
  ADD CONSTRAINT reservation_identity_legacy CHECK (
    provider_identity_scheme <> 'legacy_operation_key' OR provider_operation_id = operation_key),
  ADD CONSTRAINT reservation_fingerprint_format CHECK (
    request_fingerprint ~ '^v1:[0-9a-f]{64}$');
CREATE UNIQUE INDEX budget_reservations_provider_operation_key
  ON budget_reservations (provider_operation_id) WHERE provider_identity_scheme = 'reservation_v1';

-- The database, not the caller, assigns the provider identity of every new
-- reservation. A legacy identity cannot be created any more.
CREATE FUNCTION budget_reservation_identity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  NEW.provider_identity_scheme := 'reservation_v1';
  NEW.provider_operation_id := 'glr1-' || NEW.id::text;
  RETURN NEW;
END;
$$;
CREATE TRIGGER budget_reservation_identity BEFORE INSERT ON budget_reservations
  FOR EACH ROW EXECUTE FUNCTION budget_reservation_identity();
""" + _GUARD_HEAD + _NEW_IMMUTABLE + _GUARD_TAIL

DOWNGRADE = r"""
DROP TRIGGER IF EXISTS budget_reservation_identity ON budget_reservations;
DROP FUNCTION IF EXISTS budget_reservation_identity();
""" + _GUARD_HEAD + _GUARD_TAIL + r"""
DROP INDEX IF EXISTS budget_reservations_provider_operation_key;
ALTER TABLE budget_reservations
  DROP COLUMN IF EXISTS provider_identity_scheme,
  DROP COLUMN IF EXISTS provider_operation_id,
  DROP COLUMN IF EXISTS request_fingerprint;
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
