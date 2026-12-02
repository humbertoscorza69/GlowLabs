"""Jobs, results, audit events and usage events."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy import text

from glowlabs.api.deps import OrgContext, require_org
from glowlabs.api.errors import ApiError, not_found
from glowlabs.api.schemas import JobCreate, JobKind
from glowlabs.api.schemas_out import (
    AuditEventList,
    JobCancelResult,
    JobList,
    JobOut,
    JobResultOut,
    JobSubmitted,
    UsageEventList,
)
from glowlabs.domain import brief
from glowlabs.domain.synthetic_evidence import DEFAULT_SET
from glowlabs.jobs.queue import PROVIDER_KINDS, IdempotencyConflict, request_cancel, submit_job

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["jobs"])

_JOB_COLUMNS = (
    "id, organization_id, brand_id, kind, input, schema_version, status, attempt, max_attempts,"
    " progress, progress_stage, error, created_by, created_at, started_at, finished_at,"
    " cancel_requested_at"
)


def _usage_row(row) -> dict:
    data = dict(row)
    if data["cost_amount"] is not None:
        data["cost_amount"] = str(data["cost_amount"])  # decimal as string, never float
    return data


def _brief_input(body: JobCreate, request: Request, ctx: OrgContext) -> dict:
    """Input of an ``evidence_brief`` job: the chosen goal as it is now, and the
    name of the synthetic evidence set. Both are read here, under the caller's
    tenant; the caller only names a goal."""
    if body.input is not None:
        raise ApiError(422, "validation_error", "This job kind takes no input.",
                       details=[{"field": "input", "code": "not_allowed_for_kind"}])
    if body.goal_id is None:
        raise ApiError(422, "validation_error", "A brief needs a goal.",
                       details=[{"field": "goal_id", "code": "missing"}])
    # Offline only: the deterministic fake must be switched on explicitly.
    if request.app.state.settings.ai_provider != "fake":
        raise ApiError(409, "provider_not_configured",
                       "No AI provider is configured for this job kind.")
    if not ctx.conn.execute(text("SELECT 1 FROM brands WHERE id = :id"), {"id": body.brand_id}).scalar():
        raise not_found("brand_not_found")
    # Row-level security limits this to the caller's organization; the brand
    # condition keeps a goal of another brand of the same organization out.
    goal = ctx.conn.execute(
        text("SELECT * FROM brand_goals WHERE id = :id AND brand_id = :brand"),
        {"id": body.goal_id, "brand": body.brand_id},
    ).mappings().first()
    if goal is None:
        raise not_found("goal_not_found")
    if goal["status"] == "archived":
        raise ApiError(409, "goal_archived", "An archived goal cannot be used for a brief.")
    return {"goal_id": str(goal["id"]), "goal": brief.goal_snapshot(dict(goal)), "evidence_set": DEFAULT_SET}


def _require_job(ctx: OrgContext, job_id: UUID) -> dict:
    row = ctx.conn.execute(
        text(f"SELECT {_JOB_COLUMNS} FROM jobs WHERE id = :id"), {"id": job_id}
    ).mappings().first()
    if row is None:
        raise not_found("job_not_found")
    return dict(row)


@router.post("/jobs", response_model=JobSubmitted)
def create_job(
    body: JobCreate,
    request: Request,
    response: Response,
    idempotency_key: Annotated[str, Header(min_length=8, max_length=128)],
    ctx: OrgContext = Depends(require_org),
) -> dict:
    ctx.require("job:submit")
    job_input: dict = {}
    if body.goal_id is not None and body.kind != brief.KIND:
        raise ApiError(422, "validation_error", "This job kind takes no goal.",
                       details=[{"field": "goal_id", "code": "not_allowed_for_kind"}])
    if body.kind == brief.KIND:
        job_input = _brief_input(body, request, ctx)
    elif body.kind in PROVIDER_KINDS:
        if body.input is None:
            raise ApiError(422, "validation_error", "This job kind needs an input.",
                           details=[{"field": "input", "code": "missing"}])
        # The only provider is the deterministic fake, and it must be switched
        # on explicitly. Its simulated-outcome controls (``fake_*``) are part
        # of this input, so they are unreachable under any other setting.
        if request.app.state.settings.ai_provider != "fake":
            raise ApiError(409, "provider_not_configured",
                           "No AI provider is configured for this job kind.")
        job_input = body.input.model_dump()
    elif body.input is not None:
        raise ApiError(422, "validation_error", "This job kind takes no input.",
                       details=[{"field": "input", "code": "not_allowed_for_kind"}])
    brand = ctx.conn.execute(
        text("SELECT 1 FROM brands WHERE id = :id"), {"id": body.brand_id}
    ).scalar()
    if not brand:
        raise not_found("brand_not_found")
    try:
        job, created = submit_job(
            ctx.conn,
            org_id=ctx.org_id,
            brand_id=body.brand_id,
            kind=body.kind,
            idempotency_key=idempotency_key,
            user_id=ctx.user_id,
            actor_label=ctx.email,
            job_input=job_input,
        )
    except IdempotencyConflict as exc:
        raise ApiError(
            409,
            "idempotency_key_reused",
            "This Idempotency-Key was already used for a different request.",
        ) from exc
    response.status_code = 201 if created else 200
    return {**_require_job(ctx, job["id"]), "idempotent_replay": not created}


@router.get("/jobs", response_model=JobList)
def list_jobs(
    ctx: OrgContext = Depends(require_org),
    brand_id: UUID | None = None,
    kind: JobKind | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    ctx.require("job:read")
    rows = ctx.conn.execute(
        text(
            f"SELECT {_JOB_COLUMNS} FROM jobs"
            " WHERE (CAST(:brand AS uuid) IS NULL OR brand_id = :brand)"
            " AND (CAST(:kind AS text) IS NULL OR kind = :kind)"
            " ORDER BY created_at DESC, id LIMIT :limit"
        ),
        {"brand": brand_id, "kind": kind, "limit": limit},
    ).mappings().all()
    return {"items": [dict(r) for r in rows]}


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("job:read")
    return _require_job(ctx, job_id)


@router.get("/jobs/{job_id}/result", response_model=JobResultOut)
def get_job_result(job_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("job:read")
    _require_job(ctx, job_id)
    row = ctx.conn.execute(
        text(
            "SELECT job_id, schema_version, result, result_hash, attempt, created_at"
            " FROM job_results WHERE job_id = :id"
        ),
        {"id": job_id},
    ).mappings().first()
    if row is None:
        raise not_found("result_not_available")
    return dict(row)


@router.post("/jobs/{job_id}/cancel", response_model=JobCancelResult)
def cancel_job(job_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("job:cancel")
    job, outcome = request_cancel(
        ctx.conn, job_id=job_id, user_id=ctx.user_id, actor_label=ctx.email
    )
    if outcome == "not_found":
        raise not_found("job_not_found")
    if outcome == "not_cancellable":
        raise ApiError(409, "job_not_cancellable", "The job has already finished.")
    return {**_require_job(ctx, job_id), "cancel_outcome": outcome}


@router.get("/jobs/{job_id}/events", response_model=AuditEventList)
def job_events(job_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    """Timeline of one job, for anyone who may read the job."""
    ctx.require("job:read")
    _require_job(ctx, job_id)
    rows = ctx.conn.execute(
        text(
            "SELECT id, actor_label, action, entity_type, entity_id, job_id, data, created_at"
            " FROM audit_events WHERE job_id = :id ORDER BY created_at, id"
        ),
        {"id": job_id},
    ).mappings().all()
    return {"items": [dict(r) for r in rows]}


@router.get("/jobs/{job_id}/usage", response_model=UsageEventList)
def job_usage(job_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("usage:read")
    _require_job(ctx, job_id)
    rows = ctx.conn.execute(
        text("SELECT * FROM usage_events WHERE job_id = :id ORDER BY attempt"), {"id": job_id}
    ).mappings().all()
    return {"items": [_usage_row(r) for r in rows]}


@router.get("/audit-events", response_model=AuditEventList)
def list_audit_events(
    ctx: OrgContext = Depends(require_org),
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    ctx.require("audit:read")
    rows = ctx.conn.execute(
        text(
            "SELECT id, actor_label, action, entity_type, entity_id, job_id, data, created_at"
            " FROM audit_events ORDER BY created_at DESC, id LIMIT :limit"
        ),
        {"limit": limit},
    ).mappings().all()
    return {"items": [dict(r) for r in rows]}


@router.get("/usage-events", response_model=UsageEventList)
def list_usage_events(
    ctx: OrgContext = Depends(require_org),
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    ctx.require("usage:read")
    rows = ctx.conn.execute(
        text("SELECT * FROM usage_events ORDER BY created_at DESC, id LIMIT :limit"),
        {"limit": limit},
    ).mappings().all()
    return {"items": [_usage_row(r) for r in rows]}
