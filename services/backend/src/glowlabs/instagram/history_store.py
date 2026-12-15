"""Database side of the historical import, run by the worker under the job's
tenant context. Every write here happens in a transaction that has already
proved, with the job's lease guard, that this worker still owns the job.

The import row (``instagram_imports``) is the checkpoint: counters, the
oldest and newest media stored, the oldest timestamp read with the number of
skipped items counted at that second (``checkpoint_at``,
``checkpoint_skipped``), and the provider's cursor (informational, see
``glowlabs.domain.instagram_history``). Stored media is never removed here,
whatever happens to the attempt.

Lock order inside a page transaction: job (lease guard) -> connection
(shared) -> import, as in ``glowlabs.instagram.grants``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from glowlabs.domain.instagram_history import parse_timestamp
from glowlabs.instagram.store import ACTOR, NotSyncable, upsert_media
from glowlabs.jobs.records import audit

ACTIVE = ("queued", "running", "waiting")


def load_import(conn: Connection, *, job_id: UUID, job_input: dict[str, Any]) -> dict[str, Any]:
    """The import this job runs, while it may still run. Raises
    ``NotSyncable`` otherwise."""
    try:
        import_id = UUID(str(job_input.get("import_id")))
    except ValueError:
        raise NotSyncable("invalid_job_input") from None
    row = conn.execute(
        text("SELECT id, brand_id, connection_id, status, item_limit, page_size, run_items,"
             " oldest_posted_at, checkpoint_at, checkpoint_skipped FROM instagram_imports"
             " WHERE id = :id AND job_id = :job"),
        {"id": import_id, "job": job_id},
    ).mappings().first()
    if row is None or row["status"] not in ACTIVE:
        raise NotSyncable("instagram_import_not_active")
    if str(row["connection_id"]) != str(job_input.get("connection_id")):
        raise NotSyncable("invalid_job_input")
    return dict(row)


# Most media ids sent to the handler as already stored at the checkpoint.
KNOWN_LIMIT = 10000


def task_for(conn: Connection, row: dict[str, Any], attempt: int) -> dict[str, Any]:
    """What the handler needs besides the token: where to start and how much
    it may read. Each attempt starts one second after the checkpoint
    (``until`` is exclusive in Meta's paging); nothing read yet: the newest.
    That second is read again, so the handler also gets the ids already
    stored at it and how many skipped items were counted at it: those are
    neither stored, counted nor charged to the limit again. Without that, a
    run whose limit is smaller than the media sharing the checkpoint's second
    reads only what it already has and never moves on."""
    checkpoint = row["checkpoint_at"] or row["oldest_posted_at"]
    known: list[str] = []
    if checkpoint is not None:
        known = list(conn.execute(
            text("SELECT ig_media_id FROM instagram_media WHERE connection_id = :c"
                 " AND posted_at >= :at AND posted_at < :at + interval '1 second' LIMIT :n"),
            {"c": row["connection_id"], "at": checkpoint, "n": KNOWN_LIMIT},
        ).scalars())
    return {
        "until": int((checkpoint + timedelta(seconds=1)).timestamp()) if checkpoint else None,
        "remaining": max(0, row["item_limit"] - row["run_items"]),
        "page_size": row["page_size"],
        "attempt": attempt,
        "known_ids": known,
        "boundary_skipped": row["checkpoint_skipped"] if row["checkpoint_at"] is not None else 0,
    }


def mark_running(conn: Connection, *, job_id: UUID) -> None:
    conn.execute(
        text("UPDATE instagram_imports SET status = 'running', started_at = coalesce(started_at, now()),"
             " error_code = NULL, updated_at = now()"
             " WHERE job_id = :job AND status IN ('queued', 'running', 'waiting')"),
        {"job": job_id},
    )


def store_page(conn: Connection, *, org_id: UUID, job_id: UUID, ig_user_id: str,
               page: dict[str, Any]) -> dict[str, Any]:
    """Store one validated page and advance the checkpoint. Raises
    ``LookupError`` when the import or its connection is no longer the one
    this job was started for; the caller's transaction then stores nothing."""
    connection_id = conn.execute(text("SELECT connection_id FROM instagram_imports WHERE job_id = :job"),
                                 {"job": job_id}).scalar()
    if connection_id is None:
        raise LookupError("instagram_import_not_active")
    connection = conn.execute(
        text("SELECT id, status, source, ig_user_id FROM instagram_connections WHERE id = :id FOR SHARE"),
        {"id": connection_id},
    ).mappings().first()
    row = conn.execute(
        text("SELECT id, brand_id, connection_id, status FROM instagram_imports"
             " WHERE job_id = :job FOR UPDATE"),
        {"job": job_id},
    ).mappings().first()
    if row is None or row["status"] != "running" or row["connection_id"] != connection_id:
        raise LookupError("instagram_import_not_active")
    if connection is None or connection["status"] != "connected" or connection["ig_user_id"] != ig_user_id:
        raise LookupError("instagram_connection_changed")

    new = updated = 0
    times = [parse_timestamp(item["timestamp"]) for item in page["items"]]
    for item in page["items"]:
        if upsert_media(conn, org_id=org_id, brand_id=row["brand_id"], connection_id=connection["id"],
                        source=connection["source"], job_id=job_id, item=item):
            new += 1
        else:
            updated += 1
    skipped = page.get("skipped", 0)
    checkpoint = page.get("checkpoint") or {}
    return dict(conn.execute(
        text("UPDATE instagram_imports SET pages_done = pages_done + 1,"
             " run_items = run_items + :read, items_seen = items_seen + :seen,"
             " items_new = items_new + :new, items_updated = items_updated + :updated,"
             " items_skipped = items_skipped + :skipped,"
             " provider_media_count = coalesce(:provider, provider_media_count),"
             " oldest_posted_at = least(oldest_posted_at, :oldest),"
             " newest_posted_at = greatest(newest_posted_at, :newest),"
             " checkpoint_skipped = CASE WHEN CAST(:cp_at AS timestamptz) IS NULL THEN checkpoint_skipped"
             "   WHEN checkpoint_at IS NULL OR CAST(:cp_at AS timestamptz) < checkpoint_at THEN :cp_skipped"
             "   WHEN CAST(:cp_at AS timestamptz) = checkpoint_at THEN checkpoint_skipped + :cp_skipped"
             "   ELSE checkpoint_skipped END,"
             " checkpoint_at = least(checkpoint_at, CAST(:cp_at AS timestamptz)),"
             " next_cursor = :cursor, updated_at = now() WHERE id = :id"
             " RETURNING provider_media_count,"
             " (SELECT count(*) FROM instagram_media WHERE connection_id = :connection) AS stored"),
        {"read": len(page["items"]) + skipped, "seen": len(page["items"]), "new": new,
         "updated": updated, "skipped": skipped, "provider": page.get("provider_media_count"),
         "oldest": min(times) if times else None, "newest": max(times) if times else None,
         "cursor": page.get("next_cursor"), "id": row["id"], "connection": connection["id"],
         "cp_at": checkpoint.get("at"), "cp_skipped": checkpoint.get("skipped", 0)},
    ).mappings().one())


def finish(conn: Connection, *, org_id: UUID, job_id: UUID, result: dict[str, Any]) -> None:
    """In the transaction that commits the job result. Raises ``LookupError``
    when the import is gone (disconnected while the job ran)."""
    exhausted = result["exhausted"]
    row = conn.execute(
        text("UPDATE instagram_imports SET status = :status, pause_reason = :pause,"
             " exhausted = :exhausted, next_cursor = CASE WHEN :exhausted THEN NULL ELSE next_cursor END,"
             " error_code = NULL, finished_at = now(), updated_at = now()"
             " WHERE job_id = :job AND status = 'running' RETURNING id, brand_id, items_seen, items_new"),
        {"status": "completed" if exhausted else "paused", "pause": None if exhausted else "item_limit",
         "exhausted": exhausted, "job": job_id},
    ).mappings().first()
    if row is None:
        raise LookupError("instagram_import_not_active")
    audit(conn, org_id=org_id, actor_label=ACTOR,
          action="instagram.history_completed" if exhausted else "instagram.history_paused",
          entity_type="instagram_import", entity_id=row["id"], job_id=job_id,
          data={"brand_id": str(row["brand_id"]), "source": result["source"], "pages": result["pages"],
                "items": result["items"], "read_only": True})


def record_attempt_end(conn: Connection, *, org_id: UUID, job_id: UUID, status: str,
                       error_code: str | None, token_ref: str | None = None) -> None:
    """After an attempt that did not succeed, from the job's new status:
    ``retry_wait`` -> waiting, ``dead_letter`` -> paused (attempts
    exhausted), ``failed`` -> failed, ``cancelled`` -> cancelled. A token Meta
    no longer accepts also ends the connection, as the quick sync does, but
    only while it is still the token this attempt used (``token_ref``)."""
    values: dict[str, Any] = {"job": job_id, "code": (error_code or "")[:60] or None}
    if status == "retry_wait":
        sql = ("status = 'waiting', error_code = :code,"
               " rate_limit_hits = rate_limit_hits + CASE WHEN :code = 'meta_rate_limited' THEN 1 ELSE 0 END")
    elif status == "dead_letter":
        sql = "status = 'paused', pause_reason = 'attempts_exhausted', error_code = :code, finished_at = now()"
    elif status == "failed":
        sql = "status = 'failed', error_code = :code, finished_at = now()"
    elif status == "cancelled":
        sql = "status = 'cancelled', finished_at = now()"
    else:
        return
    row = conn.execute(
        text(f"UPDATE instagram_imports SET {sql}, updated_at = now()"
             " WHERE job_id = :job AND status IN ('queued', 'running', 'waiting')"
             " RETURNING id, brand_id, connection_id"),
        values,
    ).mappings().first()
    if row is not None and status in ("failed", "cancelled", "dead_letter"):
        audit(conn, org_id=org_id, actor_label=ACTOR, action=f"instagram.history_{status}",
              entity_type="instagram_import", entity_id=row["id"], job_id=job_id,
              data={"brand_id": str(row["brand_id"]), "error_code": error_code})
    if status == "failed" and error_code == "meta_token_invalid":
        connection_id = row["connection_id"] if row is not None else conn.execute(
            text("SELECT connection_id FROM instagram_imports WHERE job_id = :job"), {"job": job_id}
        ).scalar()
        if connection_id is not None:
            invalidate_token(conn, org_id=org_id, job_id=job_id, connection_id=connection_id,
                             token_ref=token_ref)


def invalidate_token(conn: Connection, *, org_id: UUID, job_id: UUID, connection_id: UUID,
                     token_ref: str | None) -> None:
    """Delete the token Meta refused. Only that token: when the connection was
    authorized again while the attempt ran, the new token stays. No
    ``token_ref`` (the attempt never read one): nothing is deleted."""
    if token_ref is None:
        return
    updated = conn.execute(
        text("UPDATE instagram_connections SET status = 'reauthorization_required',"
             " token_ciphertext = NULL, token_expires_at = NULL, last_error = 'meta_token_invalid',"
             " updated_at = now() WHERE id = :id AND status = 'connected'"
             " AND encode(sha256(token_ciphertext), 'hex') = :ref RETURNING brand_id"),
        {"id": connection_id, "ref": token_ref},
    ).first()
    if updated is not None:
        audit(conn, org_id=org_id, actor_label=ACTOR, action="instagram.reauthorization_required",
              entity_type="instagram_connection", entity_id=connection_id, job_id=job_id,
              data={"brand_id": str(updated.brand_id), "reason": "meta_token_invalid"})
