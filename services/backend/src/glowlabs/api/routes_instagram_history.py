"""Historical Instagram import of a brand (docs/instagram.md). Read-only.

One import at a time per connection. An import that stopped (paused at its
item limit, out of attempts, cancelled, or failed while the connection is
usable again) continues from its checkpoint; stored media is never removed
by stopping, cancelling or resuming. The job is the truth about whether an
import is still active: a row that says active while its job has ended is
reported (and, before any change, rewritten) as what the job says.
"""

from __future__ import annotations

import uuid
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import Connection, text

from glowlabs.api.deps import OrgContext, require_org
from glowlabs.api.errors import ApiError, not_found
from glowlabs.api.schemas import InstagramHistoryStart
from glowlabs.api.schemas_instagram import (
    InstagramHistoryCancelled,
    InstagramHistoryStarted,
    InstagramHistoryView,
)
from glowlabs.domain import instagram_history
from glowlabs.instagram.grants import lock_brand
from glowlabs.integrations.meta.mock import get_meta
from glowlabs.jobs.queue import request_cancel, submit_job

router = APIRouter(prefix="/api/v1/orgs/{org_id}/brands/{brand_id}/instagram", tags=["instagram"])

ACTIVE = ("queued", "running", "waiting")
_IMPORT_COLUMNS = (
    "i.id, i.connection_id, i.status, i.pause_reason, i.error_code, i.job_id, i.runs, i.item_limit,"
    " i.page_size, i.exhausted, i.pages_done, i.run_items, i.items_seen, i.items_new, i.items_updated,"
    " i.items_skipped, i.rate_limit_hits, i.provider_media_count, i.oldest_posted_at,"
    " i.newest_posted_at, i.created_at, i.started_at, i.updated_at, i.finished_at, j.status AS job_status"
)
# What an import row that still says "active" really is, by its job's end.
_JOB_ENDED = {
    "dead_letter": ("paused", "attempts_exhausted"),
    "failed": ("failed", None),
    "cancelled": ("cancelled", None),
}


def _require_brand(ctx: OrgContext, brand_id: UUID) -> None:
    if not ctx.conn.execute(text("SELECT 1 FROM brands WHERE id = :id"), {"id": brand_id}).scalar():
        raise not_found("brand_not_found")


def _latest(conn: Connection, connection_id: UUID) -> dict[str, Any] | None:
    row = conn.execute(
        text(f"SELECT {_IMPORT_COLUMNS} FROM instagram_imports i LEFT JOIN jobs j ON j.id = i.job_id"
             " WHERE i.connection_id = :c ORDER BY i.created_at DESC, i.id LIMIT 1"), {"c": connection_id},
    ).mappings().first()
    if row is None:
        return None
    data = dict(row)
    if data["status"] in ACTIVE and data["job_status"] in _JOB_ENDED:
        data["status"], pause = _JOB_ENDED[data["job_status"]]
        data["pause_reason"] = pause or data["pause_reason"]
        if data["job_status"] != "cancelled" and data["error_code"] is None:
            data["error_code"] = "attempts_exhausted" if data["job_status"] == "dead_letter" else "job_failed"
    return data


def _reconcile(conn: Connection, row: dict[str, Any]) -> None:
    """Write what the job says into a row that still says active."""
    conn.execute(
        text("UPDATE instagram_imports SET status = :status, pause_reason = :pause, error_code = :code,"
             " finished_at = coalesce(finished_at, now()), updated_at = now()"
             " WHERE id = :id AND status IN ('queued', 'running', 'waiting') AND status <> :status"),
        {"status": row["status"], "pause": row["pause_reason"], "code": row["error_code"], "id": row["id"]},
    )


def _resumable(row: dict[str, Any], connection_status: str) -> bool:
    if row["exhausted"]:
        return False
    return row["status"] in ("paused", "cancelled") or (
        row["status"] == "failed" and connection_status == "connected")


def _stored_total(conn: Connection, brand_id: UUID) -> int:
    return conn.execute(text("SELECT count(*) FROM instagram_media WHERE brand_id = :b"),
                        {"b": brand_id}).scalar_one()


def _import_view(row: dict[str, Any] | None, *, stored_total: int, connection_status: str) -> dict | None:
    if row is None:
        return None
    count = row["provider_media_count"]
    if row["exhausted"]:
        percent: int | None = 100
    elif count:
        percent = min(100, round(100 * stored_total / count))
    else:
        percent = None
    return {**row, "progress_percent": percent, "resumable": _resumable(row, connection_status)}


def _connection(conn: Connection, brand_id: UUID, *, lock: bool = False) -> Any | None:
    return conn.execute(
        text("SELECT id, status, source, profile FROM instagram_connections WHERE brand_id = :b"
             + (" FOR UPDATE" if lock else "")), {"b": brand_id},
    ).mappings().first()


def _coverage(conn: Connection, brand_id: UUID, row: dict[str, Any] | None,
              profile: dict[str, Any] | None) -> dict[str, Any]:
    stats = conn.execute(
        text("SELECT count(*) AS total, min(posted_at) AS oldest, max(posted_at) AS newest,"
             " count(*) FILTER (WHERE posted_at < now() - make_interval(days => :days)) AS old,"
             " count(*) FILTER (WHERE EXISTS (SELECT 1 FROM jsonb_each_text(unavailable) e"
             "   WHERE e.value = 'permission_not_granted')) AS no_permission"
             " FROM instagram_media WHERE brand_id = :b"),
        {"b": brand_id, "days": instagram_history.INSIGHTS_RETENTION_DAYS},
    ).mappings().one()
    by_type = {r.kind: r.n for r in conn.execute(
        text("SELECT coalesce(media_product_type, 'unknown') AS kind, count(*) AS n FROM instagram_media"
             " WHERE brand_id = :b GROUP BY 1 ORDER BY 1"), {"b": brand_id})}
    unavailable = [{"metric": r.metric, "reason": r.reason, "count": r.n} for r in conn.execute(
        text("SELECT e.key AS metric, e.value AS reason, count(*) AS n FROM instagram_media m,"
             " jsonb_each_text(m.unavailable) e WHERE m.brand_id = :b GROUP BY 1, 2 ORDER BY 1, 2"),
        {"b": brand_id})]
    provider = row["provider_media_count"] if row else None
    if provider is None and isinstance(profile, dict) and isinstance(profile.get("media_count"), int):
        provider = profile["media_count"]
    gaps = instagram_history.coverage_gaps(
        has_import=row is not None, exhausted=bool(row and row["exhausted"]),
        items_seen=row["items_seen"] if row else 0, items_skipped=row["items_skipped"] if row else 0,
        stored_total=stats["total"], provider_media_count=provider,
        older_than_retention=stats["old"], permission_not_granted=stats["no_permission"])
    return {"stored_total": stats["total"], "oldest_posted_at": stats["oldest"],
            "newest_posted_at": stats["newest"], "provider_media_count": provider,
            "by_product_type": by_type, "unavailable": unavailable, "gaps": gaps}


@router.post("/history", response_model=InstagramHistoryStarted)
def start_history(brand_id: UUID, request: Request, response: Response,
                  body: InstagramHistoryStart | None = None, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("instagram:sync")
    _require_brand(ctx, brand_id)
    settings = request.app.state.settings
    if get_meta(settings) is None:
        raise ApiError(409, "meta_not_configured", "The Instagram connection is not configured.")
    body = body or InstagramHistoryStart()
    # Locked: two requests at once cannot both start an import, and an
    # approval or disconnect cannot run in between (lock order of
    # glowlabs.instagram.grants).
    lock_brand(ctx.conn, brand_id)
    connection = _connection(ctx.conn, brand_id, lock=True)
    if connection is None or connection["status"] != "connected":
        raise ApiError(409, "instagram_not_connected", "Connect an Instagram account first.")
    if connection["source"] != settings.meta_mode:
        raise ApiError(409, "meta_mode_mismatch", "This connection was made in another mode. Connect again.")
    latest = _latest(ctx.conn, connection["id"])
    if latest is not None:
        _reconcile(ctx.conn, latest)
        if latest["status"] in ACTIVE:
            response.status_code = 200
            return {"import": _import_view(latest, stored_total=_stored_total(ctx.conn, brand_id),
                                           connection_status=connection["status"]),
                    "already_running": True}
    # A run reads at most this many media; a resumed run counts from zero.
    limit = body.max_items or settings.instagram_import_max_items
    if latest is not None and not body.restart and _resumable(latest, connection["status"]):
        import_id = latest["id"]
        ctx.conn.execute(
            text("UPDATE instagram_imports SET runs = runs + 1, status = 'queued', pause_reason = NULL,"
                 " error_code = NULL, run_items = 0, item_limit = :limit, finished_at = NULL,"
                 " updated_at = now() WHERE id = :id"), {"limit": limit, "id": import_id},
        )
    else:
        import_id = ctx.conn.execute(
            text("INSERT INTO instagram_imports (organization_id, brand_id, connection_id, item_limit,"
                 " page_size, created_by) VALUES (:org, :brand, :c, :limit, :size, :uid) RETURNING id"),
            {"org": ctx.org_id, "brand": brand_id, "c": connection["id"], "limit": limit,
             "size": settings.instagram_import_page_size, "uid": ctx.user_id},
        ).scalar_one()
    job, _created = submit_job(
        ctx.conn, org_id=ctx.org_id, brand_id=brand_id, kind=instagram_history.KIND,
        idempotency_key=f"instagram-history:{uuid.uuid4().hex}", user_id=ctx.user_id,
        actor_label=ctx.email, job_input={"connection_id": str(connection["id"]), "import_id": str(import_id)},
    )
    ctx.conn.execute(text("UPDATE instagram_imports SET job_id = :job WHERE id = :id"),
                     {"job": job["id"], "id": import_id})
    response.status_code = 201
    row = _latest(ctx.conn, connection["id"])
    return {"import": _import_view(row, stored_total=_stored_total(ctx.conn, brand_id),
                                   connection_status=connection["status"]),
            "already_running": False}


@router.get("/history", response_model=InstagramHistoryView)
def get_history(brand_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("instagram:read")
    _require_brand(ctx, brand_id)
    connection = _connection(ctx.conn, brand_id)
    row = _latest(ctx.conn, connection["id"]) if connection is not None else None
    total = _stored_total(ctx.conn, brand_id)
    status = connection["status"] if connection is not None else "not_connected"
    return {"import": _import_view(row, stored_total=total, connection_status=status),
            "coverage": _coverage(ctx.conn, brand_id, row, connection["profile"] if connection else None)}


@router.post("/history/cancel", response_model=InstagramHistoryCancelled)
def cancel_history(brand_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    """Stop the active import. Stored media and the checkpoint are kept; the
    import can be resumed."""
    ctx.require("instagram:sync")
    _require_brand(ctx, brand_id)
    # No lock on the connection: the worker's page transaction locks job ->
    # connection -> import, and request_cancel below locks the job. Holding
    # the connection first would deadlock with it.
    lock_brand(ctx.conn, brand_id)
    connection = _connection(ctx.conn, brand_id)
    row = _latest(ctx.conn, connection["id"]) if connection is not None else None
    if row is None or row["status"] not in ACTIVE:
        if row is not None:
            _reconcile(ctx.conn, row)
        raise ApiError(409, "import_not_active", "There is no import to cancel.")
    _job, outcome = (request_cancel(ctx.conn, job_id=row["job_id"], user_id=ctx.user_id,
                                    actor_label=ctx.email) if row["job_id"] else (None, "not_found"))
    if outcome in ("cancelled", "not_found", "not_cancellable"):
        # No worker owns the job: the import ends now. A running one ends
        # when its worker stops the handler.
        ctx.conn.execute(
            text("UPDATE instagram_imports SET status = 'cancelled', finished_at = now(), updated_at = now()"
                 " WHERE id = :id AND status IN ('queued', 'running', 'waiting')"), {"id": row["id"]},
        )
    row = _latest(ctx.conn, connection["id"])
    return {"import": _import_view(row, stored_total=_stored_total(ctx.conn, brand_id),
                                   connection_status=connection["status"])}
