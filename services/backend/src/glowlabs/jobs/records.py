"""Usage and audit records written by the job queue (see ``glowlabs.jobs.queue``,
which re-exports these names)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text


@dataclass
class Usage:
    """Measured facts about one attempt. ``None`` means not measured.

    The provider fields default to what an attempt without any AI call
    records (the ``brand_snapshot`` kind). ``model`` is the model the
    provider reported; ``requested_model`` is what the caller asked for.
    Neither is ever filled from the other."""

    outcome: str
    duration_ms: int | None = None
    cpu_user_ms: int | None = None
    cpu_system_ms: int | None = None
    peak_memory_bytes: int | None = None
    resources_null_reason: str | None = None
    usage_source: str = "worker_measured"
    provider: str | None = None
    requested_model: str | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    tokens_null_reason: str | None = "no_ai_invocation"
    # Decimal as a string, never a float.
    cost_amount: str | None = None
    cost_currency: str | None = None
    cost_kind: str | None = None
    cost_null_reason: str | None = "local_compute_not_metered"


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


def record_usage(conn: Connection, claim: Any, usage: Usage) -> UUID:
    return conn.execute(
        text(
            "INSERT INTO usage_events (organization_id, job_id, attempt, kind, outcome,"
            " usage_source, duration_ms, cpu_user_ms, cpu_system_ms, peak_memory_bytes,"
            " resources_null_reason, provider, requested_model, model, input_tokens,"
            " output_tokens, tokens_null_reason, cost_amount, cost_currency, cost_kind,"
            " cost_null_reason)"
            " VALUES (:org, :job, :attempt, 'job_attempt', :outcome, :source,"
            " :duration, :cpu_user, :cpu_system, :rss, :res_reason, :provider,"
            " :requested_model, :model, :input_tokens, :output_tokens, :tokens_reason,"
            " CAST(:cost_amount AS numeric), :cost_currency, :cost_kind, :cost_reason)"
            " RETURNING id"
        ),
        {
            "org": claim.organization_id,
            "job": claim.job_id,
            "attempt": claim.attempt,
            "outcome": usage.outcome,
            "source": usage.usage_source,
            "duration": usage.duration_ms,
            "cpu_user": usage.cpu_user_ms,
            "cpu_system": usage.cpu_system_ms,
            "rss": usage.peak_memory_bytes,
            "res_reason": usage.resources_null_reason,
            "provider": usage.provider,
            "requested_model": usage.requested_model,
            "model": usage.model,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "tokens_reason": usage.tokens_null_reason,
            "cost_amount": usage.cost_amount,
            "cost_currency": usage.cost_currency,
            "cost_kind": usage.cost_kind,
            "cost_reason": usage.cost_null_reason,
        },
    ).scalar_one()
