"""PostgreSQL-backed durable job queue.

Delivery is at-least-once. Safety comes from three mechanisms:

* Idempotency key (tenant + kind + key): a repeated submission returns the
  existing job instead of creating a second one.
* Lease + heartbeat: a worker that stops renewing its lease loses the job,
  which becomes claimable again (bounded by ``max_attempts``). Ownership ends
  when the lease expires, whether or not another worker has claimed the job
  yet: an expired lease cannot be renewed and cannot commit anything.
* Fencing token: every ownership change increments it. Every worker write is
  guarded by the token it was given, so a worker that lost ownership cannot
  commit anything, however late it wakes up.
* Cancellation precedence: once ``cancel_requested`` is persisted, the attempt
  can only end as ``cancelled``, whatever the handler reported.

Every worker write follows the same two steps inside one transaction: lock the
job row, then run the guarded UPDATE. The lease is compared with
``clock_timestamp()`` in that UPDATE, so the check uses database time taken
after the lock was obtained, not the transaction start (``now()``) and not the
worker's clock. Recovery (``claim_next_job``) needs the same row lock, so
nothing can take the job between the check and the commit.

All functions take a connection whose transaction already carries the tenant
context (see ``glowlabs.db.engine``); RLS scopes every statement.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from glowlabs.domain.snapshot import SCHEMA_VERSION, sha256_hex

JOB_KINDS = ("brand_snapshot",)
TERMINAL = ("succeeded", "failed", "cancelled", "dead_letter")

_ACTIVE = "'running', 'cancel_requested'"


def _owned(statuses: str = _ACTIVE) -> str:
    """WHERE clause proving the caller still owns the job: same fencing token,
    same owner, an allowed status and a lease that has not expired."""
    return (
        "id = :job_id AND fencing_token = :token AND lease_owner = :worker"
        f" AND status IN ({statuses}) AND lease_expires_at > clock_timestamp()"
    )


class StaleLeaseError(Exception):
    """The worker no longer owns the job; nothing was written."""


class IdempotencyConflict(Exception):
    """Same idempotency key reused with a different request."""


@dataclass(frozen=True)
class Claim:
    job_id: UUID
    organization_id: UUID
    fencing_token: int
    attempt: int
    worker_id: str

    @property
    def guard(self) -> dict[str, Any]:
        return {"job_id": self.job_id, "token": self.fencing_token, "worker": self.worker_id}


@dataclass
class Usage:
    """Measured facts about one attempt. ``None`` means not measured."""

    outcome: str
    duration_ms: int | None = None
    cpu_user_ms: int | None = None
    cpu_system_ms: int | None = None
    peak_memory_bytes: int | None = None
    resources_null_reason: str | None = None


def audit(
    conn: Connection,
    *,
    org_id: UUID,
    actor_label: str,
    action: str,
    entity_type: str,
    entity_id: UUID | None,
    actor_user_id: UUID | None = None,
    job_id: UUID | None = None,
    data: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO audit_events (organization_id, actor_user_id, actor_label, action,"
            " entity_type, entity_id, job_id, data)"
            " VALUES (:org, :uid, :label, :action, :etype, :eid, :job, CAST(:data AS jsonb))"
        ),
        {
            "org": org_id,
            "uid": actor_user_id,
            "label": actor_label,
            "action": action,
            "etype": entity_type,
            "eid": entity_id,
            "job": job_id,
            "data": json.dumps(data or {}),
        },
    )


# --- API side ---------------------------------------------------------------


def submit_job(
    conn: Connection,
    *,
    org_id: UUID,
    brand_id: UUID,
    kind: str,
    idempotency_key: str,
    user_id: UUID,
    actor_label: str,
) -> tuple[dict[str, Any], bool]:
    """Create a job once. Returns ``(job, created)``."""
    request_hash = sha256_hex(
        {"kind": kind, "brand_id": str(brand_id), "schema_version": SCHEMA_VERSION}
    )
    row = conn.execute(
        text(
            "INSERT INTO jobs (organization_id, brand_id, kind, schema_version,"
            " idempotency_key, request_hash, created_by)"
            " VALUES (:org, :brand, :kind, :schema, :key, :hash, :uid)"
            " ON CONFLICT (organization_id, kind, idempotency_key) DO NOTHING"
            " RETURNING *"
        ),
        {
            "org": org_id,
            "brand": brand_id,
            "kind": kind,
            "schema": SCHEMA_VERSION,
            "key": idempotency_key,
            "hash": request_hash,
            "uid": user_id,
        },
    ).mappings().first()
    if row is not None:
        audit(
            conn,
            org_id=org_id,
            actor_user_id=user_id,
            actor_label=actor_label,
            action="job.submitted",
            entity_type="job",
            entity_id=row["id"],
            job_id=row["id"],
            data={"kind": kind, "brand_id": str(brand_id)},
        )
        return dict(row), True

    existing = conn.execute(
        text("SELECT * FROM jobs WHERE kind = :kind AND idempotency_key = :key"),
        {"kind": kind, "key": idempotency_key},
    ).mappings().one()
    if existing["request_hash"] != request_hash:
        raise IdempotencyConflict()
    return dict(existing), False


def request_cancel(
    conn: Connection, *, job_id: UUID, user_id: UUID, actor_label: str
) -> tuple[dict[str, Any] | None, str]:
    """Returns ``(job, outcome)``; outcome is one of
    ``not_found | cancelled | cancel_requested | already_requested | not_cancellable``."""
    job = conn.execute(
        text("SELECT * FROM jobs WHERE id = :id FOR UPDATE"), {"id": job_id}
    ).mappings().first()
    if job is None:
        return None, "not_found"
    status = job["status"]
    if status in TERMINAL:
        return dict(job), "not_cancellable"
    if status == "cancel_requested":
        return dict(job), "already_requested"

    if status in ("queued", "retry_wait"):
        # No worker owns it: cancel now. Bumping the token also blocks any
        # worker that might still hold an older claim.
        updated = conn.execute(
            text(
                "UPDATE jobs SET status = 'cancelled', cancel_requested_at = now(),"
                " finished_at = now(), fencing_token = fencing_token + 1"
                " WHERE id = :id RETURNING *"
            ),
            {"id": job_id},
        ).mappings().one()
        action, outcome = "job.cancelled", "cancelled"
    else:
        updated = conn.execute(
            text(
                "UPDATE jobs SET status = 'cancel_requested', cancel_requested_at = now()"
                " WHERE id = :id RETURNING *"
            ),
            {"id": job_id},
        ).mappings().one()
        action, outcome = "job.cancel_requested", "cancel_requested"

    audit(
        conn,
        org_id=updated["organization_id"],
        actor_user_id=user_id,
        actor_label=actor_label,
        action=action,
        entity_type="job",
        entity_id=job_id,
        job_id=job_id,
        data={"previous_status": status},
    )
    return dict(updated), outcome


# --- Worker side ------------------------------------------------------------


def claim_next(conn: Connection, worker_id: str, lease_seconds: int) -> Claim | None:
    row = conn.execute(
        text("SELECT * FROM claim_next_job(:worker, :lease)"),
        {"worker": worker_id, "lease": lease_seconds},
    ).first()
    if row is None:
        return None
    return Claim(
        job_id=row.claimed_job_id,
        organization_id=row.claimed_org_id,
        fencing_token=row.claimed_token,
        attempt=row.claimed_attempt,
        worker_id=worker_id,
    )


def _lock_job(conn: Connection, claim: Claim) -> dict[str, Any] | None:
    """Take the row lock before a guarded write and return the row's current
    status and limits. Whatever was waiting to change the job (a cancellation,
    another worker's write) has finished by the time this returns, and
    recovery skips the row until the caller's transaction ends. The returned
    values are only meaningful if the guarded write that follows succeeds."""
    row = conn.execute(
        text("SELECT status, max_attempts FROM jobs WHERE id = :job_id FOR UPDATE"),
        {"job_id": claim.job_id},
    ).mappings().first()
    return dict(row) if row is not None else None


def heartbeat(conn: Connection, claim: Claim, lease_seconds: int) -> str:
    """Renew the lease. Returns the current status (``running`` or
    ``cancel_requested``); raises ``StaleLeaseError`` if ownership was lost,
    which includes a lease that already expired."""
    _lock_job(conn, claim)
    status = conn.execute(
        text(
            "UPDATE jobs SET lease_expires_at ="
            " clock_timestamp() + make_interval(secs => :lease)"
            f" WHERE {_owned()} RETURNING status"
        ),
        {**claim.guard, "lease": lease_seconds},
    ).scalar()
    if status is None:
        raise StaleLeaseError()
    return status


def report_progress(conn: Connection, claim: Claim, percent: int, stage: str | None) -> None:
    _lock_job(conn, claim)
    updated = conn.execute(
        text(f"UPDATE jobs SET progress = :pct, progress_stage = :stage WHERE {_owned()}"),
        {**claim.guard, "pct": max(0, min(100, percent)), "stage": stage},
    ).rowcount
    if not updated:
        raise StaleLeaseError()


def _record_usage(conn: Connection, claim: Claim, usage: Usage) -> UUID:
    return conn.execute(
        text(
            "INSERT INTO usage_events (organization_id, job_id, attempt, kind, outcome,"
            " usage_source, duration_ms, cpu_user_ms, cpu_system_ms, peak_memory_bytes,"
            " resources_null_reason, tokens_null_reason, cost_null_reason)"
            " VALUES (:org, :job, :attempt, 'job_attempt', :outcome, 'worker_measured',"
            " :duration, :cpu_user, :cpu_system, :rss, :res_reason,"
            " 'no_ai_invocation', 'local_compute_not_metered')"
            " RETURNING id"
        ),
        {
            "org": claim.organization_id,
            "job": claim.job_id,
            "attempt": claim.attempt,
            "outcome": usage.outcome,
            "duration": usage.duration_ms,
            "cpu_user": usage.cpu_user_ms,
            "cpu_system": usage.cpu_system_ms,
            "rss": usage.peak_memory_bytes,
            "res_reason": usage.resources_null_reason,
        },
    ).scalar_one()


def _finish(
    conn: Connection,
    claim: Claim,
    *,
    set_clause: str,
    params: dict[str, Any],
    allowed_status: str,
    action: str,
    usage: Usage,
    data: dict[str, Any],
) -> None:
    """Guarded terminal/transition write plus its usage and audit records, all in
    the caller's transaction. If the guard matches no row, raise before writing
    anything else, so a stale worker leaves no trace. Callers that already hold
    the row lock (``fail_attempt``) simply re-acquire it."""
    _lock_job(conn, claim)
    updated = conn.execute(
        text(
            f"UPDATE jobs SET {set_clause}, lease_owner = NULL, lease_expires_at = NULL"
            f" WHERE {_owned(allowed_status)}"
        ),
        {**claim.guard, **params},
    ).rowcount
    if not updated:
        raise StaleLeaseError()
    usage_id = _record_usage(conn, claim, usage)
    audit(
        conn,
        org_id=claim.organization_id,
        actor_label=f"worker:{claim.worker_id}",
        action=action,
        entity_type="job",
        entity_id=claim.job_id,
        job_id=claim.job_id,
        data={**data, "attempt": claim.attempt, "usage_event_id": str(usage_id)},
    )


def complete(conn: Connection, claim: Claim, result: dict[str, Any], usage: Usage) -> str:
    """Commit the result. Only valid while the job is still ``running``: a
    pending cancellation wins over a finished computation."""
    result_hash = sha256_hex(result)
    _finish(
        conn,
        claim,
        set_clause="status = 'succeeded', progress = 100, finished_at = now(), error = NULL",
        params={},
        allowed_status="'running'",
        action="job.succeeded",
        usage=usage,
        data={"result_hash": result_hash},
    )
    conn.execute(
        text(
            "INSERT INTO job_results (job_id, organization_id, schema_version, result,"
            " result_hash, attempt, fencing_token)"
            " VALUES (:job, :org, :schema, CAST(:result AS jsonb), :hash, :attempt, :token)"
        ),
        {
            "job": claim.job_id,
            "org": claim.organization_id,
            "schema": result["schema_version"],
            "result": json.dumps(result, ensure_ascii=False),
            "hash": result_hash,
            "attempt": claim.attempt,
            "token": claim.fencing_token,
        },
    )
    return result_hash


def finish_cancelled(conn: Connection, claim: Claim, usage: Usage, data: dict[str, Any]) -> None:
    _finish(
        conn,
        claim,
        set_clause="status = 'cancelled', finished_at = now()",
        params={},
        allowed_status=_ACTIVE,
        action="job.cancelled",
        usage=usage,
        data=data,
    )


def fail_attempt(
    conn: Connection,
    claim: Claim,
    *,
    error: dict[str, Any],
    retryable: bool,
    retry_delay_seconds: float,
    usage: Usage,
) -> str:
    """Record a failed attempt. Returns the new status: ``retry_wait`` (bounded
    by max_attempts), ``failed`` (not retryable), ``dead_letter`` (exhausted) or
    ``cancelled``.

    A persisted cancellation wins over any failure, retryable or not, including
    a worker shutdown: the job must never run again. The status is read under
    the row lock and the write is guarded on that exact status, so a
    cancellation cannot slip in between the decision and the write."""
    locked = _lock_job(conn, claim)
    if locked is None:
        raise StaleLeaseError()

    if locked["status"] == "cancel_requested":
        _finish(
            conn,
            claim,
            set_clause="status = 'cancelled', finished_at = now()",
            params={},
            allowed_status="'cancel_requested'",
            action="job.cancelled",
            usage=replace(usage, outcome="cancelled"),
            data={
                "reason": "cancel_requested_before_failure",
                "error_code": error.get("code"),
            },
        )
        return "cancelled"

    if not retryable:
        status = "failed"
    elif claim.attempt >= locked["max_attempts"]:
        status = "dead_letter"
    else:
        status = "retry_wait"

    if status == "retry_wait":
        set_clause = (
            "status = 'retry_wait',"
            " run_after = clock_timestamp() + make_interval(secs => :delay),"
            " error = CAST(:error AS jsonb)"
        )
        params: dict[str, Any] = {"delay": retry_delay_seconds, "error": json.dumps(error)}
        data: dict[str, Any] = {
            "error_code": error.get("code"),
            "retry_delay_seconds": retry_delay_seconds,
        }
    else:
        set_clause = f"status = '{status}', finished_at = now(), error = CAST(:error AS jsonb)"
        params = {"error": json.dumps(error)}
        data = {"error_code": error.get("code")}
    _finish(
        conn,
        claim,
        set_clause=set_clause,
        params=params,
        # Only 'running': with the row locked, any other status means the
        # decision above no longer holds.
        allowed_status="'running'",
        action={
            "retry_wait": "job.retry_scheduled",
            "failed": "job.failed",
            "dead_letter": "job.dead_lettered",
        }[status],
        usage=usage,
        data=data,
    )
    return status
