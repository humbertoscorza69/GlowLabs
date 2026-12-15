"""Database side of the Instagram sync, run by the worker under the job's
tenant context. The only code that decrypts a stored token."""

from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from glowlabs.integrations.meta.crypto import TokenCipherError, decrypt_token
from glowlabs.jobs.records import audit

ACTOR = "worker"


class NotSyncable(Exception):
    """The job's connection cannot be read now. ``code`` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def load_for_sync(conn: Connection, *, job_input: dict[str, Any], settings: Any) -> dict[str, Any]:
    """What the handler needs to read the account: mode, token, account id and
    granted permissions. The token goes to the handler's standard input only;
    it is never written to the job, the result, a log or an audit event."""
    try:
        connection_id = UUID(str(job_input.get("connection_id")))
    except ValueError:
        raise NotSyncable("invalid_job_input") from None
    row = conn.execute(
        text("SELECT id, organization_id, brand_id, status, source, ig_user_id, scopes,"
             " token_ciphertext FROM instagram_connections WHERE id = :id"),
        {"id": connection_id},
    ).mappings().first()
    if row is None or row["status"] != "connected":
        raise NotSyncable("instagram_not_connected")
    if row["source"] != settings.meta_mode:
        # A live connection is never read through the mock, nor the reverse.
        raise NotSyncable("meta_mode_mismatch")
    try:
        token = decrypt_token(settings.meta_token_key, row["token_ciphertext"],
                              org_id=row["organization_id"], brand_id=row["brand_id"])
    except TokenCipherError:
        raise NotSyncable("meta_token_unreadable") from None
    return {
        "mode": row["source"], "graph_version": settings.meta_graph_version, "token": token,
        "ig_user_id": row["ig_user_id"], "scopes": list(row["scopes"] or []),
        # Which stored token this is (digest of its ciphertext), so that a
        # failure is pinned to it. Removed by the worker before the handler
        # starts; not a secret, but the handler has no use for it.
        "token_ref": token_ref(row["token_ciphertext"]),
    }


def token_ref(ciphertext: bytes | memoryview) -> str:
    return hashlib.sha256(bytes(ciphertext)).hexdigest()


def upsert_media(conn: Connection, *, org_id: UUID, brand_id: UUID, connection_id: UUID, source: str,
                 job_id: UUID, item: dict[str, Any]) -> bool:
    """Store one media item once per connection, whatever read it. Returns
    True when it was new, False when an existing row was refreshed."""
    return bool(conn.execute(
        text("INSERT INTO instagram_media (organization_id, brand_id, connection_id, ig_media_id,"
             " caption, media_type, media_product_type, permalink, posted_at, metrics,"
             " unavailable, source, job_id)"
             " VALUES (:org, :brand, :connection, :media, :caption, :type, :product, :permalink,"
             " CAST(:posted AS timestamptz), CAST(:metrics AS jsonb), CAST(:unavailable AS jsonb),"
             " :source, :job)"
             " ON CONFLICT (organization_id, connection_id, ig_media_id) DO UPDATE SET"
             " caption = EXCLUDED.caption, media_type = EXCLUDED.media_type,"
             " media_product_type = EXCLUDED.media_product_type, permalink = EXCLUDED.permalink,"
             " posted_at = EXCLUDED.posted_at, metrics = EXCLUDED.metrics,"
             " unavailable = EXCLUDED.unavailable, source = EXCLUDED.source, job_id = EXCLUDED.job_id,"
             " synced_at = now()"
             " RETURNING (xmax = 0)"),
        {"org": org_id, "brand": brand_id, "connection": connection_id,
         "media": item["ig_media_id"], "caption": item.get("caption"),
         "type": item.get("media_type"), "product": item.get("media_product_type"),
         "permalink": item.get("permalink"), "posted": item.get("timestamp"),
         "metrics": json.dumps(item["metrics"]), "unavailable": json.dumps(item["unavailable"]),
         "source": source, "job": job_id},
    ).scalar_one())


def _connection_id(conn: Connection, job_id: UUID) -> UUID | None:
    value = conn.execute(
        text("SELECT input ->> 'connection_id' FROM jobs WHERE id = :id AND kind = 'instagram_sync'"),
        {"id": job_id},
    ).scalar()
    try:
        return UUID(value) if value else None
    except ValueError:
        return None


def apply_sync(conn: Connection, *, org_id: UUID, job_id: UUID, result: dict[str, Any]) -> None:
    """Store a finished sync, in the transaction that commits the job result.
    Raises ``LookupError`` when the result does not belong to the job's
    connection as it is now; nothing is stored then."""
    connection_id = _connection_id(conn, job_id)
    row = conn.execute(
        text("SELECT id, brand_id, status, source, ig_user_id FROM instagram_connections"
             " WHERE id = :id FOR UPDATE"),
        {"id": connection_id},
    ).mappings().first() if connection_id else None
    profile = result["profile"]
    if (
        row is None or row["status"] != "connected" or row["source"] != result["source"]
        or row["ig_user_id"] != profile["ig_user_id"]
    ):
        # Disconnected or re-pointed while the job ran, or a result about
        # another account: keep nothing of it.
        raise LookupError("instagram_connection_changed")

    conn.execute(
        text("UPDATE instagram_connections SET profile = CAST(:profile AS jsonb),"
             " username = coalesce(:username, username), last_synced_at = now(),"
             " last_sync_job_id = :job, last_error = NULL, updated_at = now() WHERE id = :id"),
        {"profile": json.dumps(profile, ensure_ascii=False), "username": profile.get("username"),
         "job": job_id, "id": row["id"]},
    )
    # Upserted, never replaced: the stored media also holds what a historical
    # import read, and a quick sync must not delete it.
    for item in result["media"]:
        upsert_media(conn, org_id=org_id, brand_id=row["brand_id"], connection_id=row["id"],
                     source=result["source"], job_id=job_id, item=item)
    audit(conn, org_id=org_id, actor_label=ACTOR, action="instagram.synced",
          entity_type="instagram_connection", entity_id=row["id"], job_id=job_id,
          data={"brand_id": str(row["brand_id"]), "source": result["source"],
                "media_count": len(result["media"]),
                "insights_permission": result["insights_permission"], "read_only": True})


def record_failure(conn: Connection, *, org_id: UUID, job_id: UUID, error_code: str,
                   token_ref: str | None = None) -> None:
    """After a failed attempt. A token Meta no longer accepts is deleted and
    the connection asks to be authorized again; retrying could not help.
    Only the token the attempt used (``token_ref``): one stored by a newer
    authorization while the attempt ran stays."""
    connection_id = _connection_id(conn, job_id)
    if connection_id is None:
        return
    if error_code == "meta_token_invalid":
        updated = conn.execute(
            text("UPDATE instagram_connections SET status = 'reauthorization_required',"
                 " token_ciphertext = NULL, token_expires_at = NULL, last_error = :code,"
                 " last_sync_job_id = :job, updated_at = now()"
                 " WHERE id = :id AND status = 'connected'"
                 " AND encode(sha256(token_ciphertext), 'hex') = :ref RETURNING brand_id"),
            {"code": error_code, "job": job_id, "id": connection_id, "ref": token_ref or ""},
        ).first()
        if updated is not None:
            audit(conn, org_id=org_id, actor_label=ACTOR, action="instagram.reauthorization_required",
                  entity_type="instagram_connection", entity_id=connection_id, job_id=job_id,
                  data={"brand_id": str(updated.brand_id), "reason": error_code})
        return
    conn.execute(
        text("UPDATE instagram_connections SET last_error = :code, last_sync_job_id = :job,"
             " updated_at = now() WHERE id = :id"),
        {"code": error_code, "job": job_id, "id": connection_id},
    )
