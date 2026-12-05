"""Offline conversation workflow: synthetic inbound events and their trace.

There is no webhook and no connected account. The only way an event enters is
the synthetic endpoint below, called by a signed-in member; every stored row
says ``source = synthetic``. Storing an event queues one ``conversation_flow``
job; the worker records what the run decided. Nothing here sends a message.

Every statement runs under the tenant context set by ``require_org``: a brand
or event of another organization is invisible (404).
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import text

from glowlabs.api.deps import OrgContext, require_org
from glowlabs.api.errors import ApiError, not_found
from glowlabs.api.schemas import SyntheticCommentCreate
from glowlabs.api.schemas_out import ConversationEventList, ConversationEventSubmitted, ConversationTrace
from glowlabs.domain import conversation
from glowlabs.jobs.queue import IdempotencyConflict, audit, submit_job

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["conversations"])

_EVENT_COLUMNS = (
    "id, organization_id, brand_id, platform, kind, source, external_event_id, post_id,"
    " comment_id, author_id, author_username, body, eligibility, flow_name, job_id, outcome,"
    " denial_reason, created_at, processed_at"
)


def _require_brand(ctx: OrgContext, brand_id: UUID) -> None:
    if not ctx.conn.execute(text("SELECT 1 FROM brands WHERE id = :id"), {"id": brand_id}).scalar():
        raise not_found("brand_not_found")


def _find_event(ctx: OrgContext, platform: str, external_event_id: str, comment_id: str) -> dict | None:
    row = ctx.conn.execute(
        text(f"SELECT {_EVENT_COLUMNS} FROM conversation_events WHERE platform = :platform"
             " AND (external_event_id = :event OR comment_id = :comment)"
             " ORDER BY (external_event_id = :event) DESC LIMIT 1"),
        {"platform": platform, "event": external_event_id, "comment": comment_id},
    ).mappings().first()
    return dict(row) if row else None


@router.post("/brands/{brand_id}/conversation-events/synthetic",
             response_model=ConversationEventSubmitted)
def create_synthetic_comment(
    brand_id: UUID, body: SyntheticCommentCreate, response: Response,
    ctx: OrgContext = Depends(require_org),
) -> dict:
    """Store one synthetic Instagram comment and queue its run. A repeated
    event (same event id, or same comment id) returns the first one: 200,
    ``duplicate: true``, and nothing new is queued or recorded."""
    ctx.require("conversation:simulate")
    _require_brand(ctx, brand_id)
    values = body.model_dump()
    row = ctx.conn.execute(
        text(
            "INSERT INTO conversation_events (organization_id, brand_id, platform, kind, source,"
            " external_event_id, post_id, comment_id, author_id, author_username, body,"
            " eligibility, flow_name, created_by)"
            " VALUES (:org, :brand, 'instagram', 'comment', 'synthetic', :external_event_id,"
            " :post_id, :comment_id, :author_id, :author_username, :text,"
            " CAST(:eligibility AS jsonb), :flow, :uid)"
            " ON CONFLICT DO NOTHING"
            f" RETURNING {_EVENT_COLUMNS}"
        ),
        {**values, "eligibility": body.eligibility.model_dump_json(), "org": ctx.org_id,
         "brand": brand_id, "flow": conversation.DEFAULT_FLOW, "uid": ctx.user_id},
    ).mappings().first()
    if row is None:
        existing = _find_event(ctx, "instagram", body.external_event_id, body.comment_id)
        if existing is None:  # cannot happen under one tenant; never guess
            raise ApiError(409, "event_conflict", "The event could not be stored.")
        audit(ctx.conn, org_id=ctx.org_id, actor_user_id=ctx.user_id, actor_label=ctx.email,
              action="conversation.event_duplicate", entity_type="conversation_event",
              entity_id=existing["id"], job_id=existing["job_id"],
              data={"external_event_id": body.external_event_id, "comment_id": body.comment_id,
                    "post_id": existing["post_id"], "simulated": True})
        response.status_code = 200
        return {**existing, "duplicate": True}

    event = dict(row)
    try:
        job, _created = submit_job(
            ctx.conn, org_id=ctx.org_id, brand_id=brand_id, kind=conversation.KIND,
            idempotency_key=f"conversation-event:{event['id']}", user_id=ctx.user_id,
            actor_label=ctx.email,
            job_input={"event": conversation.event_snapshot(event),
                       "flow": conversation.DEFAULT_FLOW, "transport": "fake"},
        )
    except IdempotencyConflict as exc:  # a new event id cannot collide
        raise ApiError(409, "event_conflict", "The event could not be queued.") from exc
    ctx.conn.execute(text("UPDATE conversation_events SET job_id = :job WHERE id = :id"),
                     {"job": job["id"], "id": event["id"]})
    audit(ctx.conn, org_id=ctx.org_id, actor_user_id=ctx.user_id, actor_label=ctx.email,
          action="conversation.event_received", entity_type="conversation_event",
          entity_id=event["id"], job_id=job["id"],
          data={"external_event_id": event["external_event_id"], "post_id": event["post_id"],
                "comment_id": event["comment_id"], "source": "synthetic", "simulated": True,
                "brand_id": str(brand_id)})
    response.status_code = 201
    return {**event, "job_id": job["id"], "duplicate": False}


@router.get("/brands/{brand_id}/conversation-events", response_model=ConversationEventList)
def list_events(
    brand_id: UUID, ctx: OrgContext = Depends(require_org),
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    ctx.require("conversation:read")
    _require_brand(ctx, brand_id)
    rows = ctx.conn.execute(
        text(f"SELECT {_EVENT_COLUMNS} FROM conversation_events WHERE brand_id = :brand"
             " ORDER BY created_at DESC, id LIMIT :limit"),
        {"brand": brand_id, "limit": limit},
    ).mappings().all()
    return {"items": [dict(r) for r in rows]}


@router.get("/conversation-events/{event_id}", response_model=ConversationTrace)
def get_trace(event_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    """Diagnostic view of one event: the event, its job, and every record the
    run produced, each traceable to the post and the event."""
    ctx.require("conversation:read")
    event = ctx.conn.execute(
        text(f"SELECT {_EVENT_COLUMNS} FROM conversation_events WHERE id = :id"), {"id": event_id}
    ).mappings().first()
    if event is None:
        raise not_found("conversation_event_not_found")

    def rows(sql: str) -> list[dict[str, Any]]:
        return [dict(r) for r in ctx.conn.execute(text(sql), {"id": event_id}).mappings().all()]

    job = ctx.conn.execute(
        text("SELECT id, status, attempt, error, finished_at FROM jobs WHERE id = :id"),
        {"id": event["job_id"]},
    ).mappings().first()
    result = ctx.conn.execute(
        text("SELECT result FROM job_results WHERE job_id = :id"), {"id": event["job_id"]}
    ).scalar()
    return {
        "simulated": True,
        "notice": conversation.NOTICE,
        "event": dict(event),
        "job": dict(job) if job else None,
        "policy": (result or {}).get("policy"),
        "steps": (result or {}).get("steps", []),
        "reply_intents": rows(
            "SELECT id, event_id, contact_id, job_id, flow_name, node_id, channel, body, status,"
            " transport, transport_ref, policy, created_at FROM reply_intents"
            " WHERE event_id = :id ORDER BY created_at, id"),
        "contacts": rows(
            "SELECT id, brand_id, platform, platform_user_id, username, stage, source, synthetic,"
            " first_event_id, last_event_id, event_count, created_at, updated_at FROM contacts"
            " WHERE id IN (SELECT contact_id FROM handoffs WHERE event_id = :id)"
            " OR first_event_id = :id OR last_event_id = :id ORDER BY created_at, id"),
        "handoffs": rows(
            "SELECT id, event_id, contact_id, job_id, reason, status, created_at FROM handoffs"
            " WHERE event_id = :id ORDER BY created_at, id"),
        "audit_events": rows(
            "SELECT id, actor_label, action, entity_type, entity_id, job_id, data, created_at"
            " FROM audit_events WHERE job_id = (SELECT job_id FROM conversation_events WHERE id = :id)"
            " ORDER BY created_at, id"),
    }
