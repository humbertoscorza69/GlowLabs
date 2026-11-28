"""Operational budgets, reservations and an append-only budget ledger.

Semantics are specified in docs/budgets.md. Internal cost control only; this is
not customer billing.

Revision ID: 0005
Revises: 0004
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TABLE budgets (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  category        text NOT NULL CHECK (category IN (
                    'ai_inference', 'research', 'media_processing', 'other')),
  -- NULL: any provider in the category.
  provider        text CHECK (provider ~ '^[a-z0-9]+([._-][a-z0-9]+)*$' AND length(provider) <= 60),
  period_month    date NOT NULL CHECK (extract(day FROM period_month) = 1),
  currency        text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  limit_amount    numeric(18, 6) NOT NULL CHECK (limit_amount >= 0),
  status          text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'closed')),
  version         integer NOT NULL DEFAULT 1,
  created_by      uuid REFERENCES users (id),
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (organization_id, id)
);
-- One budget per organization, scope and month.
CREATE UNIQUE INDEX budgets_scope_key
  ON budgets (organization_id, category, coalesce(provider, ''), period_month);

CREATE TABLE budget_reservations (
  id                uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id   uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  budget_id         uuid NOT NULL,
  job_id            uuid,
  operation_key     text NOT NULL CHECK (length(operation_key) BETWEEN 8 AND 200),
  request_hash      text NOT NULL,
  description       text CHECK (length(description) <= 200),
  -- Estimate decided before the operation runs. Never an actual charge.
  amount_reserved   numeric(18, 6) NOT NULL CHECK (amount_reserved > 0),
  currency          text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  status            text NOT NULL DEFAULT 'reserved' CHECK (status IN (
                      'reserved', 'settled', 'released', 'reconciliation_required')),
  -- Set, in its own committed transaction, just before the request is sent to
  -- the provider. From then on a charge may exist.
  dispatched_at     timestamptz,
  -- What the provider reported. Present only once settled; unknown is NULL.
  actual_amount     numeric(18, 6) CHECK (actual_amount >= 0),
  resolution_reason text,
  resolution_note   text CHECK (length(resolution_note) <= 500),
  resolved_by       uuid REFERENCES users (id),
  expires_at        timestamptz NOT NULL,
  created_by        uuid REFERENCES users (id),
  actor_label       text NOT NULL,
  created_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  closed_at         timestamptz,
  PRIMARY KEY (id),
  UNIQUE (organization_id, id),
  -- Idempotency: one reservation per operation and tenant.
  UNIQUE (organization_id, operation_key),
  FOREIGN KEY (organization_id, budget_id) REFERENCES budgets (organization_id, id),
  FOREIGN KEY (organization_id, job_id) REFERENCES jobs (organization_id, id),
  CONSTRAINT reservation_actual_iff_settled CHECK ((status = 'settled') = (actual_amount IS NOT NULL)),
  CONSTRAINT reservation_reason_when_not_charged CHECK (
    status NOT IN ('released', 'reconciliation_required') OR resolution_reason IS NOT NULL),
  CONSTRAINT reservation_closed_iff_final CHECK (
    (status IN ('settled', 'released')) = (closed_at IS NOT NULL))
);
CREATE INDEX budget_reservations_budget_idx ON budget_reservations (organization_id, budget_id, status);
CREATE INDEX budget_reservations_job_idx ON budget_reservations (job_id) WHERE job_id IS NOT NULL;
CREATE INDEX budget_reservations_open_idx ON budget_reservations (expires_at) WHERE status = 'reserved';

CREATE TABLE budget_ledger (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  budget_id       uuid NOT NULL,
  reservation_id  uuid NOT NULL,
  entry_type      text NOT NULL CHECK (entry_type IN (
                    'reserved', 'dispatched', 'settled', 'released', 'reconciliation_required')),
  -- 'estimate' and 'actual' amounts are different kinds and are never summed.
  amount          numeric(18, 6),
  amount_kind     text CHECK (amount_kind IN ('estimate', 'actual')),
  currency        text,
  reason          text,
  actor_user_id   uuid REFERENCES users (id),
  actor_label     text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY (organization_id, budget_id) REFERENCES budgets (organization_id, id),
  FOREIGN KEY (organization_id, reservation_id) REFERENCES budget_reservations (organization_id, id),
  -- Each transition is recorded once, however often it is requested.
  UNIQUE (reservation_id, entry_type),
  CONSTRAINT ledger_amount_has_kind CHECK ((amount IS NULL) = (amount_kind IS NULL))
);
CREATE INDEX budget_ledger_budget_idx ON budget_ledger (organization_id, budget_id, created_at);

-- Final reservations and reserved amounts cannot be rewritten, by anyone.
CREATE FUNCTION budget_reservation_guard() RETURNS trigger LANGUAGE plpgsql AS $$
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
     OR NEW.job_id IS DISTINCT FROM OLD.job_id THEN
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
CREATE TRIGGER budget_reservation_guard BEFORE UPDATE ON budget_reservations
  FOR EACH ROW EXECUTE FUNCTION budget_reservation_guard();

-- Close one open reservation whose operation will not report any more:
-- released if it was never dispatched, reconciliation_required if a charge
-- may exist. Idempotent. Internal: only called by the functions below.
CREATE FUNCTION budget_close_open_reservation(p_id uuid, p_cause text, p_actor text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  r budget_reservations%ROWTYPE;
  v_status text;
  v_reason text;
BEGIN
  SELECT * INTO r FROM budget_reservations WHERE id = p_id AND status = 'reserved' FOR UPDATE;
  IF NOT FOUND THEN
    RETURN;
  END IF;
  IF r.dispatched_at IS NULL THEN
    v_status := 'released';
    v_reason := p_cause || '_before_dispatch';
  ELSE
    v_status := 'reconciliation_required';
    v_reason := p_cause || '_charge_unresolved';
  END IF;
  UPDATE budget_reservations
     SET status = v_status, resolution_reason = v_reason,
         closed_at = CASE WHEN v_status = 'released' THEN clock_timestamp() END
   WHERE id = r.id;
  INSERT INTO budget_ledger (organization_id, budget_id, reservation_id, entry_type, reason, actor_label)
  VALUES (r.organization_id, r.budget_id, r.id, v_status, v_reason, p_actor)
  ON CONFLICT (reservation_id, entry_type) DO NOTHING;
  INSERT INTO audit_events (organization_id, actor_label, action, entity_type, entity_id, job_id, data)
  VALUES (r.organization_id, p_actor, 'budget.reservation_' || v_status, 'budget_reservation', r.id,
          r.job_id, jsonb_build_object('reason', v_reason, 'budget_id', r.budget_id));
END;
$$;

-- A job that reaches a final state, by any path (worker, API cancellation,
-- queue recovery), closes the reservations it still holds open.
CREATE FUNCTION budget_on_job_final() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_id uuid;
BEGIN
  FOR v_id IN SELECT id FROM budget_reservations WHERE job_id = NEW.id AND status = 'reserved' LOOP
    PERFORM budget_close_open_reservation(v_id, 'job_' || NEW.status, 'system:budget');
  END LOOP;
  RETURN NULL;
END;
$$;
CREATE TRIGGER budget_on_job_final AFTER UPDATE OF status ON jobs
  FOR EACH ROW
  WHEN (NEW.status IN ('succeeded', 'failed', 'cancelled', 'dead_letter')
        AND OLD.status IS DISTINCT FROM NEW.status)
  EXECUTE FUNCTION budget_on_job_final();

-- Sweep: open reservations past their expiry whose job (if any) is no longer
-- running. Cross-tenant, like claim_next_job, so it is a narrow function.
CREATE FUNCTION budget_expire_stale_reservations() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_id uuid;
  v_count integer := 0;
BEGIN
  FOR v_id IN
    SELECT r.id FROM budget_reservations r
     WHERE r.status = 'reserved' AND r.expires_at < clock_timestamp()
       AND NOT EXISTS (
         SELECT 1 FROM jobs j WHERE j.id = r.job_id
            AND j.status IN ('queued', 'running', 'cancel_requested', 'retry_wait'))
     ORDER BY r.expires_at
     FOR UPDATE OF r SKIP LOCKED
  LOOP
    PERFORM budget_close_open_reservation(v_id, 'expired', 'system:budget');
    v_count := v_count + 1;
  END LOOP;
  RETURN v_count;
END;
$$;

REVOKE ALL ON FUNCTION budget_close_open_reservation(uuid, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION budget_on_job_final() FROM PUBLIC;
REVOKE ALL ON FUNCTION budget_expire_stale_reservations() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION budget_expire_stale_reservations() TO glowlabs_worker;

ALTER TABLE budgets ENABLE ROW LEVEL SECURITY;
ALTER TABLE budget_reservations ENABLE ROW LEVEL SECURITY;
ALTER TABLE budget_ledger ENABLE ROW LEVEL SECURITY;
CREATE POLICY budgets_tenant ON budgets
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
CREATE POLICY budget_reservations_tenant ON budget_reservations
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
CREATE POLICY budget_ledger_tenant ON budget_ledger
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

-- The ledger is append-only for runtime roles. Only the API manages budgets;
-- both runtime roles may reserve and settle.
GRANT SELECT, INSERT, UPDATE ON budgets TO glowlabs_app;
GRANT SELECT ON budgets TO glowlabs_worker;
GRANT SELECT, INSERT, UPDATE ON budget_reservations TO glowlabs_app, glowlabs_worker;
GRANT SELECT, INSERT ON budget_ledger TO glowlabs_app, glowlabs_worker;
"""

DOWNGRADE = r"""
DROP TRIGGER IF EXISTS budget_on_job_final ON jobs;
DROP FUNCTION IF EXISTS budget_expire_stale_reservations();
DROP FUNCTION IF EXISTS budget_on_job_final();
DROP FUNCTION IF EXISTS budget_close_open_reservation(uuid, text, text);
DROP TABLE IF EXISTS budget_ledger, budget_reservations, budgets CASCADE;
DROP FUNCTION IF EXISTS budget_reservation_guard();
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
