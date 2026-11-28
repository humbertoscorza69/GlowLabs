"""Durable job queue, results, audit events and usage events, with RLS.

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TABLE jobs (
  id                  uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id     uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  brand_id            uuid NOT NULL,
  kind                text NOT NULL CHECK (kind IN ('brand_snapshot')),
  schema_version      text NOT NULL,
  status              text NOT NULL DEFAULT 'queued' CHECK (status IN (
                        'queued', 'running', 'cancel_requested', 'retry_wait',
                        'succeeded', 'failed', 'cancelled', 'dead_letter')),
  idempotency_key     text NOT NULL CHECK (length(idempotency_key) BETWEEN 8 AND 128),
  request_hash        text NOT NULL,
  attempt             integer NOT NULL DEFAULT 0,
  max_attempts        integer NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 10),
  -- Incremented on every ownership change. A worker may only write while it
  -- still holds the token it was given at claim time.
  fencing_token       bigint NOT NULL DEFAULT 0,
  lease_owner         text,
  lease_expires_at    timestamptz,
  run_after           timestamptz NOT NULL DEFAULT now(),
  progress            integer NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
  progress_stage      text,
  error               jsonb,
  created_by          uuid NOT NULL REFERENCES users (id),
  created_at          timestamptz NOT NULL DEFAULT now(),
  started_at          timestamptz,
  finished_at         timestamptz,
  cancel_requested_at timestamptz,
  PRIMARY KEY (id),
  UNIQUE (organization_id, id),
  -- Idempotency is scoped to tenant and operation.
  UNIQUE (organization_id, kind, idempotency_key),
  FOREIGN KEY (organization_id, brand_id) REFERENCES brands (organization_id, id)
);
CREATE INDEX jobs_tenant_status_idx ON jobs (organization_id, status, created_at DESC);
CREATE INDEX jobs_claimable_idx ON jobs (run_after, created_at)
  WHERE status IN ('queued', 'retry_wait', 'running', 'cancel_requested');

CREATE TABLE job_results (
  -- Primary key on job_id: a job can have at most one committed result.
  job_id          uuid PRIMARY KEY,
  organization_id uuid NOT NULL,
  schema_version  text NOT NULL,
  result          jsonb NOT NULL,
  result_hash     text NOT NULL,
  attempt         integer NOT NULL,
  fencing_token   bigint NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (organization_id, job_id) REFERENCES jobs (organization_id, id) ON DELETE CASCADE
);

CREATE TABLE audit_events (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  actor_user_id   uuid REFERENCES users (id),
  actor_label     text NOT NULL,
  action          text NOT NULL,
  entity_type     text NOT NULL,
  entity_id       uuid,
  job_id          uuid,
  data            jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY (organization_id, job_id) REFERENCES jobs (organization_id, id)
);
CREATE INDEX audit_events_tenant_idx ON audit_events (organization_id, created_at DESC);
CREATE INDEX audit_events_job_idx ON audit_events (organization_id, job_id);

CREATE TABLE usage_events (
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id       uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  job_id                uuid NOT NULL,
  attempt               integer NOT NULL,
  kind                  text NOT NULL CHECK (kind IN ('job_attempt')),
  outcome               text NOT NULL,
  usage_source          text NOT NULL,
  -- Measured values. NULL means "not measured"; the reason says why.
  duration_ms           bigint,
  cpu_user_ms           bigint,
  cpu_system_ms         bigint,
  peak_memory_bytes        bigint,
  resources_null_reason text,
  provider              text,
  model                 text,
  input_tokens          bigint,
  output_tokens         bigint,
  tokens_null_reason    text,
  cost_amount           numeric(18, 6),
  cost_currency         text,
  cost_kind             text CHECK (cost_kind IN ('actual', 'estimated', 'allocated')),
  cost_null_reason      text,
  created_at            timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY (organization_id, job_id) REFERENCES jobs (organization_id, id) ON DELETE CASCADE,
  -- One usage record per attempt, however many times its commit is retried.
  UNIQUE (job_id, attempt, kind),
  -- Unknown is NULL plus a reason, never a fabricated zero.
  CONSTRAINT usage_tokens_known_or_reason CHECK (
    (input_tokens IS NOT NULL AND output_tokens IS NOT NULL) OR tokens_null_reason IS NOT NULL),
  CONSTRAINT usage_cost_known_or_reason CHECK (
    (cost_amount IS NOT NULL AND cost_currency IS NOT NULL AND cost_kind IS NOT NULL)
    OR (cost_amount IS NULL AND cost_null_reason IS NOT NULL)),
  CONSTRAINT usage_resources_known_or_reason CHECK (
    (cpu_user_ms IS NOT NULL AND cpu_system_ms IS NOT NULL AND peak_memory_bytes IS NOT NULL)
    OR resources_null_reason IS NOT NULL)
);
CREATE INDEX usage_events_tenant_idx ON usage_events (organization_id, created_at DESC);

ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_events ENABLE ROW LEVEL SECURITY;

CREATE POLICY jobs_tenant ON jobs
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
CREATE POLICY job_results_tenant ON job_results
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
CREATE POLICY audit_events_tenant ON audit_events
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());
CREATE POLICY usage_events_tenant ON usage_events
  USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

-- Audit and usage are append-only for runtime roles: no UPDATE, no DELETE.
GRANT SELECT, INSERT, UPDATE ON jobs TO glowlabs_app;
GRANT SELECT, UPDATE ON jobs TO glowlabs_worker;
GRANT SELECT ON job_results TO glowlabs_app;
GRANT SELECT, INSERT ON job_results TO glowlabs_worker;
GRANT SELECT, INSERT ON audit_events TO glowlabs_app, glowlabs_worker;
GRANT SELECT ON usage_events TO glowlabs_app;
GRANT SELECT, INSERT ON usage_events TO glowlabs_worker;

-- Claiming is the one cross-tenant operation: the worker does not know which
-- organization has work. This function picks one job, bumps its fencing token
-- and tells the worker which tenant context to enter. It also recovers jobs
-- whose worker died (expired lease), bounded by max_attempts.
CREATE FUNCTION claim_next_job(p_worker text, p_lease_seconds integer)
RETURNS TABLE (claimed_job_id uuid, claimed_org_id uuid, claimed_token bigint, claimed_attempt integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  j jobs%ROWTYPE;
BEGIN
  LOOP
    SELECT * INTO j FROM jobs
     WHERE (status IN ('queued', 'retry_wait') AND run_after <= now())
        OR (status IN ('running', 'cancel_requested') AND lease_expires_at < now())
     ORDER BY created_at, id
     LIMIT 1
     FOR UPDATE SKIP LOCKED;
    IF NOT FOUND THEN
      RETURN;
    END IF;

    IF j.status = 'cancel_requested' THEN
      -- Cancellation was requested and the owning worker is gone.
      UPDATE jobs SET status = 'cancelled', finished_at = now(), lease_owner = NULL,
             lease_expires_at = NULL, fencing_token = j.fencing_token + 1
       WHERE id = j.id;
      INSERT INTO audit_events (organization_id, actor_label, action, entity_type, entity_id, job_id, data)
      VALUES (j.organization_id, 'system:queue', 'job.cancelled', 'job', j.id, j.id,
              jsonb_build_object('reason', 'lease_expired_while_cancelling',
                                 'previous_owner', j.lease_owner, 'attempt', j.attempt));
      CONTINUE;
    END IF;

    IF j.status = 'running' THEN
      INSERT INTO audit_events (organization_id, actor_label, action, entity_type, entity_id, job_id, data)
      VALUES (j.organization_id, 'system:queue', 'job.lease_expired', 'job', j.id, j.id,
              jsonb_build_object('previous_owner', j.lease_owner, 'attempt', j.attempt,
                                 'fencing_token', j.fencing_token));
    END IF;

    IF j.attempt >= j.max_attempts THEN
      UPDATE jobs SET status = 'dead_letter', finished_at = now(), lease_owner = NULL,
             lease_expires_at = NULL, fencing_token = j.fencing_token + 1,
             error = jsonb_build_object('code', 'attempts_exhausted', 'retryable', false,
                                        'attempts', j.attempt)
       WHERE id = j.id;
      INSERT INTO audit_events (organization_id, actor_label, action, entity_type, entity_id, job_id, data)
      VALUES (j.organization_id, 'system:queue', 'job.dead_lettered', 'job', j.id, j.id,
              jsonb_build_object('attempts', j.attempt, 'reason', 'attempts_exhausted'));
      CONTINUE;
    END IF;

    UPDATE jobs SET status = 'running', attempt = j.attempt + 1,
           fencing_token = j.fencing_token + 1, lease_owner = p_worker,
           lease_expires_at = now() + make_interval(secs => p_lease_seconds),
           started_at = coalesce(j.started_at, now()), progress = 0, progress_stage = NULL,
           error = NULL
     WHERE id = j.id;
    INSERT INTO audit_events (organization_id, actor_label, action, entity_type, entity_id, job_id, data)
    VALUES (j.organization_id, 'worker:' || p_worker, 'job.claimed', 'job', j.id, j.id,
            jsonb_build_object('attempt', j.attempt + 1, 'fencing_token', j.fencing_token + 1));

    claimed_job_id := j.id;
    claimed_org_id := j.organization_id;
    claimed_token := j.fencing_token + 1;
    claimed_attempt := j.attempt + 1;
    RETURN NEXT;
    RETURN;
  END LOOP;
END;
$$;

REVOKE ALL ON FUNCTION claim_next_job(text, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION claim_next_job(text, integer) TO glowlabs_worker;
"""

DOWNGRADE = r"""
DROP FUNCTION IF EXISTS claim_next_job(text, integer);
DROP TABLE IF EXISTS usage_events, audit_events, job_results, jobs CASCADE;
"""


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
