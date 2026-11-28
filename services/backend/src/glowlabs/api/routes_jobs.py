"""Jobs, results, audit events and usage events."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy import text

from glowlabs.api.deps import OrgContext, require_org
from glowlabs.api.errors import ApiError, not_found
from glowlabs.api.schemas import JobCreate
from glowlabs.api.schemas_out import (
    AuditEventList,
    JobCancelResult,
    JobList,
    JobOut,
    JobResultOut,
    JobSubmitted,
    UsageEventList,
)
from glowlabs.jobs.queue import IdempotencyConflict, request_cancel, submit_job

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["jobs"])

_JOB_COLUMNS = (
    "id, organization_id, brand_id, kind, schema_version, status, attempt, max_attempts,"
    " progress, progress_stage, error, created_by, created_at, started_at, finished_at,"
    " cancel_requested_at"
)


def _usage_row(row) -> dict:
    data = dict(row)
    if data["cost_amount"] is not None:
        data["cost_amount"] = str(data["cost_amount"])  # decimal as string, never float
    return data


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
    response: Response,
    idempotency_key: Annotated[str, Header(min_length=8, max_length=128)],
    ctx: OrgContext = Depends(require_org),
) -> dict:
    ctx.require("job:submit")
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
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    ctx.require("job:read")
    rows = ctx.conn.execute(
        text(
            f"SELECT {_JOB_COLUMNS} FROM jobs"
            " WHERE (CAST(:brand AS uuid) IS NULL OR brand_id = :brand)"
            " ORDER BY created_at DESC, id LIMIT :limit"
        ),
        {"brand": brand_id, "limit": limit},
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
