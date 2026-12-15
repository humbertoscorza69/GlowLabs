"""Connection replacements waiting for the agency's approval (migration 0017).

A client authorizing from a link while the brand already has a usable
connection to another account (or to several needing a choice) does not
replace it. The authorization is kept here, token encrypted exactly as on
the connection and never readable by the API's role, until a member with
``instagram:connect`` approves or rejects it, it expires, or a newer one
supersedes it. Approval moves the token inside SQL
(``instagram_replacement_apply``).

Callers hold ``grants.lock_brand``; the lock order of ``grants`` applies.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from glowlabs.api.errors import ApiError
from glowlabs.instagram.grants import active_import_jobs, delete_read_data, is_renewal
from glowlabs.jobs.queue import audit

EXPIRY_ACTOR = "system:expiry"
_COLUMNS = ("id, connection_id, invitation_id, source, ig_user_id, username, candidates, scopes,"
            " base_status, base_ig_user_id, base_connected_at, requested_at, expires_at")


def _audit(conn: Connection, *, org_id: UUID, action: str, label: str, entity_id: UUID | None,
           data: dict[str, Any], user_id: UUID | None = None) -> None:
    audit(conn, org_id=org_id, actor_user_id=user_id, actor_label=label, action=action,
          entity_type="instagram_connection", entity_id=entity_id, data=data)


def purge_expired(conn: Connection, *, org_id: UUID, brand_id: UUID) -> int:
    rows = conn.execute(
        text("DELETE FROM instagram_pending_replacements WHERE brand_id = :b AND expires_at <= now()"
             " RETURNING id, connection_id, invitation_id"), {"b": brand_id},
    ).all()
    for row in rows:
        _audit(conn, org_id=org_id, action="instagram.replacement_expired", label=EXPIRY_ACTOR,
               entity_id=row.connection_id,
               data={"brand_id": str(brand_id), "replacement_id": str(row.id),
                     "invitation_id": str(row.invitation_id)})
    return len(rows)


def discard(conn: Connection, *, org_id: UUID, brand_id: UUID, reason: str, label: str,
            user_id: UUID | None = None) -> bool:
    """Delete the brand's pending replacement, if any (``reason``:
    ``superseded`` by a newer one, ``member_authorized``, ``disconnected``)."""
    row = conn.execute(
        text("DELETE FROM instagram_pending_replacements WHERE brand_id = :b"
             " RETURNING id, connection_id, invitation_id"), {"b": brand_id},
    ).first()
    if row is None:
        return False
    _audit(conn, org_id=org_id, action="instagram.replacement_discarded", label=label, user_id=user_id,
           entity_id=row.connection_id,
           data={"brand_id": str(brand_id), "replacement_id": str(row.id),
                 "invitation_id": str(row.invitation_id), "reason": reason})
    return True


def store_pending(conn: Connection, *, values: dict[str, Any], org_id: UUID, brand_id: UUID,
                  previous: Any, invitation_id: UUID, ttl_hours: int, label: str) -> UUID:
    """Keep a client's authorization as the brand's one pending replacement;
    an older one is superseded (audited). ``values`` from
    ``grants.grant_values`` (token already encrypted)."""
    discard(conn, org_id=org_id, brand_id=brand_id, reason="superseded", label=label)
    return conn.execute(
        text("INSERT INTO instagram_pending_replacements (organization_id, brand_id, connection_id,"
             " invitation_id, source, ig_user_id, username, candidates, client_business_id, scopes,"
             " token_ciphertext, token_expires_at, token_expiry_known, base_status, base_ig_user_id,"
             " base_connected_at, expires_at)"
             " VALUES (:org, :brand, :connection, :invitation, :source, :ig, :username,"
             " CAST(:candidates AS jsonb), :business, CAST(:scopes AS jsonb), :token,"
             " to_timestamp(CAST(:expires AS double precision)), :expiry_known, :base_status,"
             " :base_ig, :base_connected, now() + make_interval(hours => :ttl)) RETURNING id"),
        {**values, "connection": previous["id"], "invitation": invitation_id,
         "base_status": previous["status"], "base_ig": previous["ig_user_id"],
         "base_connected": previous["connected_at"], "ttl": ttl_hours},
    ).scalar_one()


def _proposed(row: Any) -> list[dict[str, str]]:
    if row["ig_user_id"] is not None:
        return [{"id": row["ig_user_id"], "username": row["username"]}]
    return [{"id": c.get("id"), "username": c.get("username") or c.get("id")} for c in row["candidates"]]


def find(conn: Connection, brand_id: UUID) -> Any | None:
    return conn.execute(text(f"SELECT {_COLUMNS} FROM instagram_pending_replacements WHERE brand_id = :b"),
                        {"b": brand_id}).mappings().first()


def for_invitation(conn: Connection, invitation_id: UUID) -> list[str] | None:
    """Usernames a pending replacement made through this link proposes, for
    the page of the browser that authorized it; ``None`` when there is none."""
    row = conn.execute(text(f"SELECT {_COLUMNS} FROM instagram_pending_replacements"
                            " WHERE invitation_id = :i AND expires_at > now()"),
                       {"i": invitation_id}).mappings().first()
    return None if row is None else [a["username"] for a in _proposed(row)]


def view(conn: Connection, brand_id: UUID) -> dict[str, Any] | None:
    """What the brand page shows a member who may approve. No token."""
    row = find(conn, brand_id)
    if row is None:
        return None
    current = conn.execute(
        text("SELECT username, status, (SELECT count(*) FROM instagram_media m WHERE m.connection_id = c.id)"
             " AS media, (SELECT count(*) FROM instagram_imports i WHERE i.connection_id = c.id) AS imports"
             " FROM instagram_connections c WHERE c.id = :id"), {"id": row["connection_id"]},
    ).mappings().first()
    # A replacement is never the same single account as the connection it
    # was made against (that is a renewal, applied at once), so approving it
    # deletes everything read for the current account.
    return {
        "id": row["id"], "requested_at": row["requested_at"], "expires_at": row["expires_at"],
        "invitation_id": row["invitation_id"], "proposed_accounts": _proposed(row),
        "needs_account_choice": row["ig_user_id"] is None,
        "current_username": current["username"] if current else None,
        "current_status": current["status"] if current else None,
        "media_to_delete": current["media"] if current else 0,
        "imports_to_delete": current["imports"] if current else 0,
    }


def _not_pending() -> ApiError:
    return ApiError(409, "replacement_not_pending",
                    "This replacement is no longer pending: it was approved, rejected or superseded.")


def approve(conn: Connection, *, org_id: UUID, brand_id: UUID, replacement_id: UUID, user_id: UUID,
            email: str) -> UUID:
    """Apply a pending replacement as the brand's connection, with
    ``store_grant``'s rule for what was read. All or nothing: any refusal
    raises, and the request's transaction rolls back."""
    connection = conn.execute(
        text("SELECT id, status, ig_user_id, connected_at FROM instagram_connections WHERE brand_id = :b"
             " FOR UPDATE"), {"b": brand_id},
    ).mappings().first()
    row = find(conn, brand_id)
    if row is None or row["id"] != replacement_id:
        raise _not_pending()
    if conn.execute(text("SELECT expires_at <= now() FROM instagram_pending_replacements WHERE id = :id"),
                    {"id": replacement_id}).scalar():
        raise ApiError(409, "replacement_expired", "This replacement has expired. Send the client a new link.")
    if connection is None or connection["id"] != row["connection_id"] or (
            connection["status"], connection["ig_user_id"], connection["connected_at"]) != (
            row["base_status"], row["base_ig_user_id"], row["base_connected_at"]):
        raise ApiError(409, "connection_changed",
                       "The connection changed after the client authorized. Reject this replacement.")
    if active_import_jobs(conn, connection["id"]):
        raise ApiError(409, "instagram_import_active",
                       "A history import of the current account is running. Cancel it first.")
    accounts = _proposed(row)
    keeps = is_renewal(connection, accounts)
    applied = conn.execute(text("SELECT instagram_replacement_apply(:id, :b, :uid)"),
                           {"id": replacement_id, "b": brand_id, "uid": user_id}).scalar()
    if applied is None:
        raise _not_pending()
    media = imports = 0
    if not keeps:
        media, imports = delete_read_data(conn, applied)
    _audit(conn, org_id=org_id, action="instagram.replacement_approved", label=email, user_id=user_id,
           entity_id=applied,
           data={"brand_id": str(brand_id), "replacement_id": str(replacement_id),
                 "invitation_id": str(row["invitation_id"]), "source": row["source"],
                 "ig_user_id": row["ig_user_id"], "accounts": len(accounts), "previous_ig_user_id":
                 connection["ig_user_id"], "media_deleted": media, "imports_deleted": imports,
                 "read_only": True})
    return applied


def reject(conn: Connection, *, org_id: UUID, brand_id: UUID, replacement_id: UUID, user_id: UUID,
           email: str) -> None:
    row = conn.execute(
        text("DELETE FROM instagram_pending_replacements WHERE id = :id AND brand_id = :b"
             " RETURNING connection_id, invitation_id"), {"id": replacement_id, "b": brand_id},
    ).first()
    if row is None:
        raise _not_pending()
    _audit(conn, org_id=org_id, action="instagram.replacement_rejected", label=email, user_id=user_id,
           entity_id=row.connection_id,
           data={"brand_id": str(brand_id), "replacement_id": str(replacement_id),
                 "invitation_id": str(row.invitation_id)})
