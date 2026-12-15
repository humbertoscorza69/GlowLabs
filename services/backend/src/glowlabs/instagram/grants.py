"""Storing an authorization as a brand's Instagram connection. One helper for
both ways in: a member's own authorization and a client's from a connection
link. Runs on the API's database role, inside the tenant context.

Lock order, the same on every path that changes a brand's connection, its
links or its imports (a different order between two paths can deadlock):

    brand (advisory, ``lock_brand``) -> invitations -> invitation states
    -> jobs -> connection -> pending replacement -> imports and media

The worker never takes the brand lock or a link lock; its page transaction
locks job -> connection (shared) -> import, which fits the order above.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from glowlabs.integrations.meta.api import TokenGrant
from glowlabs.integrations.meta.crypto import encrypt_token
from glowlabs.jobs.queue import request_cancel


def lock_brand(conn: Connection, brand_id: UUID) -> None:
    """Serialise every change of one brand's connection and links, also when
    the connection row does not exist yet (``FOR UPDATE`` would lock
    nothing then). Held until the transaction ends."""
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('instagram-brand:' || :b, 0))"),
                 {"b": str(brand_id)})


def active_import_jobs(conn: Connection, connection_id: UUID) -> list[UUID]:
    """Jobs of imports of this connection that may still be running."""
    return list(conn.execute(
        text("SELECT i.job_id FROM instagram_imports i JOIN jobs j ON j.id = i.job_id"
             " WHERE i.connection_id = :c AND i.status IN ('queued', 'running', 'waiting')"
             " AND j.status NOT IN ('succeeded', 'failed', 'cancelled', 'dead_letter')"),
        {"c": connection_id},
    ).scalars())


def stop_reads(conn: Connection, connection_id: UUID, *, user_id: UUID | None, actor_label: str) -> int:
    """Cancel the active history imports of a connection whose account is
    about to change (their rows go with the old account's data). A quick
    sync is left alone: its result names the old account and is discarded
    when it arrives (``apply_sync``). Takes job locks: call before locking
    the connection."""
    jobs = active_import_jobs(conn, connection_id)
    for job_id in jobs:
        request_cancel(conn, job_id=job_id, user_id=user_id, actor_label=actor_label)
    return len(jobs)


def revoke_pending_links(conn: Connection, brand_id: UUID, user_id: UUID | None) -> int:
    """Revoke the brand's pending links and close their open states.
    Invitations first, then states (the lock order above)."""
    pending = list(conn.execute(
        text("SELECT id FROM instagram_invitations WHERE brand_id = :brand AND revoked_at IS NULL"
             " AND used_at IS NULL ORDER BY id FOR UPDATE"), {"brand": brand_id},
    ).scalars())
    if not pending:
        return 0
    conn.execute(
        text("UPDATE instagram_invitation_states SET consumed_at = now(), outcome = 'link_revoked'"
             " WHERE invitation_id = ANY(:ids) AND consumed_at IS NULL"), {"ids": pending},
    )
    return conn.execute(
        text("UPDATE instagram_invitations SET revoked_at = now(), revoked_by = :uid"
             " WHERE id = ANY(:ids) AND expires_at > now()"), {"uid": user_id, "ids": pending},
    ).rowcount


def previous_connection(conn: Connection, brand_id: UUID) -> Any | None:
    return conn.execute(
        text("SELECT id, ig_user_id, username, status, connected_at FROM instagram_connections"
             " WHERE brand_id = :brand"), {"brand": brand_id},
    ).mappings().first()


def is_renewal(previous: Any | None, accounts: list[dict[str, str]]) -> bool:
    """The same single account authorized again over a usable connection."""
    return (previous is not None and previous["status"] != "disconnected" and len(accounts) == 1
            and previous["ig_user_id"] == accounts[0]["id"])


def grant_values(*, token_key: str, source: str, org_id: UUID, brand_id: UUID, grant: TokenGrant,
                 accounts: list[dict[str, str]]) -> dict[str, Any]:
    """Column values of an authorization; the token encrypted here."""
    single = accounts[0] if len(accounts) == 1 else None
    return {
        "org": org_id, "brand": brand_id,
        "status": "connected" if single else "needs_account_choice", "source": source,
        "ig": single["id"] if single else None,
        "username": (single["username"] or single["id"]) if single else None,
        "candidates": json.dumps([] if single else accounts),
        "business": grant.client_business_id, "scopes": json.dumps(list(grant.scopes)),
        "token": encrypt_token(token_key, grant.access_token, org_id=org_id, brand_id=brand_id),
        "expires": grant.expires_at, "expiry_known": grant.expiry_known,
    }


def store_grant(conn: Connection, *, token_key: str, source: str, org_id: UUID, brand_id: UUID,
                grant: TokenGrant, accounts: list[dict[str, str]], connected_by: UUID | None,
                via_invitation: UUID | None, actor_label: str) -> tuple[UUID, dict[str, str] | None, int]:
    """Store the grant as the brand's connection. Returns ``(connection id,
    the single account or None when several need a choice, media rows
    deleted)``. What an earlier authorization read is kept only when the new
    one is a single account with the same id; otherwise it is deleted, so two
    accounts' data are never mixed, and the old account's running imports
    are cancelled first. The token is encrypted here and never read back
    (this role cannot read the column). The caller holds ``lock_brand``."""
    single = accounts[0] if len(accounts) == 1 else None
    previous = previous_connection(conn, brand_id)
    same_account = is_renewal(previous, accounts)
    if previous is not None and not same_account:
        stop_reads(conn, previous["id"], user_id=connected_by, actor_label=actor_label)
    values = {**grant_values(token_key=token_key, source=source, org_id=org_id, brand_id=brand_id,
                             grant=grant, accounts=accounts),
              "uid": connected_by, "via": via_invitation}
    if previous is None:
        connection_id = conn.execute(
            text(
                "INSERT INTO instagram_connections (organization_id, brand_id, status, source, ig_user_id,"
                " username, candidates, client_business_id, scopes, token_ciphertext, token_expires_at,"
                " token_expiry_known, connected_by, connected_via_invitation, connected_at)"
                " VALUES (:org, :brand, :status, :source, :ig, :username, CAST(:candidates AS jsonb),"
                " :business, CAST(:scopes AS jsonb), :token,"
                " to_timestamp(CAST(:expires AS double precision)), :expiry_known, :uid, :via, now())"
                " RETURNING id"
            ),
            values,
        ).scalar_one()
        return connection_id, single, 0
    conn.execute(text("SELECT 1 FROM instagram_connections WHERE id = :id FOR UPDATE"),
                 {"id": previous["id"]})
    # An UPDATE, not an upsert: ``ON CONFLICT DO UPDATE`` would need to read
    # the token column, which this database role may not.
    connection_id = conn.execute(
        text(
            "UPDATE instagram_connections SET status = :status, source = :source, ig_user_id = :ig,"
            " username = :username, candidates = CAST(:candidates AS jsonb),"
            " client_business_id = :business, scopes = CAST(:scopes AS jsonb),"
            " token_ciphertext = :token,"
            " token_expires_at = to_timestamp(CAST(:expires AS double precision)),"
            " token_expiry_known = :expiry_known, connected_by = :uid,"
            " connected_via_invitation = :via, connected_at = now(),"
            " disconnected_at = NULL, last_error = NULL, updated_at = now()"
            + ("" if same_account else
               ", profile = NULL, last_synced_at = NULL, last_sync_job_id = NULL")
            + " WHERE id = :id RETURNING id"
        ),
        {**values, "id": previous["id"]},
    ).scalar_one()
    removed = 0
    if not same_account:
        removed = delete_read_data(conn, connection_id)[0]
    return connection_id, single, removed


def delete_read_data(conn: Connection, connection_id: UUID) -> tuple[int, int]:
    """Delete what was read for a connection: ``(media, imports)`` deleted."""
    media = conn.execute(text("DELETE FROM instagram_media WHERE connection_id = :id"),
                         {"id": connection_id}).rowcount
    imports = conn.execute(text("DELETE FROM instagram_imports WHERE connection_id = :id"),
                           {"id": connection_id}).rowcount
    return media, imports
