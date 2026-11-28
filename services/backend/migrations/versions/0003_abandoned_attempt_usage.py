"""Usage records for abandoned attempts (review finding R3).

When the queue recovers a job whose worker stopped renewing its lease, the
abandoned attempt now gets exactly one usage event with explicit unknowns:
every measured column is NULL, each NULL has a reason, and ``usage_source``
says the record came from recovery, not from a worker measurement.

Covers the three recovery paths of ``claim_next_job``: the attempt is retried,
the attempt had a cancellation pending, or the attempts are exhausted and the
job goes to ``dead_letter``.

Exactly once: recovery holds the job's row lock (``FOR UPDATE SKIP LOCKED``),
and ``UNIQUE (job_id, attempt, kind)`` with ``ON CONFLICT DO NOTHING`` makes a
second insert for the same attempt a no-op.

Databases already at 0002 also get a backfill for attempts abandoned before
this migration. It is derived only from audit events the old function wrote,
and is marked with its own ``usage_source``.

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

_SIGNATURE = """
CREATE OR REPLACE FUNCTION claim_next_job(p_worker text, p_lease_seconds integer)
RETURNS TABLE (claimed_job_id uuid, claimed_org_id uuid, claimed_token bigint, claimed_attempt integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  j jobs%ROWTYPE;
  v_usage_id uuid;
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
"""

# Shared tail of both versions of the function: exhaustion, then the claim.
_TAIL = """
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
"""

UPGRADE = (
    _SIGNATURE
    + r"""
    v_usage_id := NULL;
    IF j.status IN ('running', 'cancel_requested') AND j.attempt >= 1 THEN
      -- The owner of this attempt stopped renewing its lease. What the attempt
      -- consumed is unknown: record that, never a zero or an estimate.
      INSERT INTO usage_events (organization_id, job_id, attempt, kind, outcome, usage_source,
                                resources_null_reason, tokens_null_reason, cost_null_reason)
      VALUES (j.organization_id, j.id, j.attempt, 'job_attempt', 'abandoned', 'queue_recovery',
              'unknown_attempt_abandoned', 'unknown_attempt_abandoned', 'unknown_attempt_abandoned')
      ON CONFLICT (job_id, attempt, kind) DO NOTHING
      RETURNING id INTO v_usage_id;
    END IF;

    IF j.status = 'cancel_requested' THEN
      -- Cancellation was requested and the owning worker is gone.
      UPDATE jobs SET status = 'cancelled', finished_at = now(), lease_owner = NULL,
             lease_expires_at = NULL, fencing_token = j.fencing_token + 1
       WHERE id = j.id;
      INSERT INTO audit_events (organization_id, actor_label, action, entity_type, entity_id, job_id, data)
      VALUES (j.organization_id, 'system:queue', 'job.cancelled', 'job', j.id, j.id,
              jsonb_build_object('reason', 'lease_expired_while_cancelling',
                                 'previous_owner', j.lease_owner, 'attempt', j.attempt,
                                 'usage_event_id', v_usage_id));
      CONTINUE;
    END IF;

    IF j.status = 'running' THEN
      INSERT INTO audit_events (organization_id, actor_label, action, entity_type, entity_id, job_id, data)
      VALUES (j.organization_id, 'system:queue', 'job.lease_expired', 'job', j.id, j.id,
              jsonb_build_object('previous_owner', j.lease_owner, 'attempt', j.attempt,
                                 'fencing_token', j.fencing_token,
                                 'usage_event_id', v_usage_id));
    END IF;
"""
    + _TAIL
    + r"""
-- Backfill: attempts the 0002 function abandoned without a usage record.
INSERT INTO usage_events (organization_id, job_id, attempt, kind, outcome, usage_source,
                          resources_null_reason, tokens_null_reason, cost_null_reason)
SELECT DISTINCT a.organization_id, a.job_id, (a.data->>'attempt')::integer, 'job_attempt',
       'abandoned', 'migration_0003_backfill',
       'unknown_attempt_abandoned', 'unknown_attempt_abandoned', 'unknown_attempt_abandoned'
  FROM audit_events a
 WHERE a.actor_label = 'system:queue'
   AND a.job_id IS NOT NULL
   AND (a.action = 'job.lease_expired'
        OR (a.action = 'job.cancelled'
            AND a.data->>'reason' = 'lease_expired_while_cancelling'))
   AND (a.data->>'attempt') ~ '^[0-9]+$'
   AND (a.data->>'attempt')::integer >= 1
ON CONFLICT (job_id, attempt, kind) DO NOTHING;
"""
)

# The 0002 function, restored verbatim in behaviour. Usage rows written by 0003
# stay: usage is append-only.
DOWNGRADE = (
    _SIGNATURE
    + r"""
    IF j.status = 'cancel_requested' THEN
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
"""
    + _TAIL
)


def _run_script(script: str) -> None:
    op.get_bind().connection.driver_connection.execute(script)


def upgrade() -> None:
    _run_script(UPGRADE)


def downgrade() -> None:
    _run_script(DOWNGRADE)
