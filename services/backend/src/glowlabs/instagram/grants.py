"""Storing an authorization as a brand's Instagram connection. One helper for
both ways in: a member's own authorization and a client's from a connection
link. Runs on the API's database role, inside the tenant context."""

from __future__ import annotations

import json
from uuid import UUID

from sqlalchemy import Connection, text

from glowlabs.integrations.meta.api import TokenGrant
from glowlabs.integrations.meta.crypto import encrypt_token


def store_grant(conn: Connection, *, token_key: str, source: str, org_id: UUID, brand_id: UUID,
                grant: TokenGrant, accounts: list[dict[str, str]], connected_by: UUID | None,
                via_invitation: UUID | None) -> tuple[UUID, dict[str, str] | None, int]:
    """Store the grant as the brand's connection. Returns ``(connection id,
    the single account or None when several need a choice, media rows
    deleted)``. What an earlier authorization read is kept only when the new
    one is a single account with the same id; otherwise it is deleted, so two
    accounts' data are never mixed. The token is encrypted here and never
    read back (this role cannot read the column)."""
    single = accounts[0] if len(accounts) == 1 else None
    previous = conn.execute(
        text("SELECT id, ig_user_id, status FROM instagram_connections WHERE brand_id = :brand FOR UPDATE"),
        {"brand": brand_id},
    ).mappings().first()
    values = {
        "org": org_id, "brand": brand_id,
        "status": "connected" if single else "needs_account_choice", "source": source,
        "ig": single["id"] if single else None,
        "username": (single["username"] or single["id"]) if single else None,
        "candidates": json.dumps([] if single else accounts),
        "business": grant.client_business_id, "scopes": json.dumps(list(grant.scopes)),
        "token": encrypt_token(token_key, grant.access_token, org_id=org_id, brand_id=brand_id),
        "expires": grant.expires_at, "expiry_known": grant.expiry_known, "uid": connected_by,
        "via": via_invitation,
    }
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
    # An UPDATE, not an upsert: ``ON CONFLICT DO UPDATE`` would need to read
    # the token column, which this database role may not.
    same_account = (single is not None and previous["ig_user_id"] == single["id"]
                    and previous["status"] != "disconnected")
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
        removed = conn.execute(
            text("DELETE FROM instagram_media WHERE connection_id = :id"), {"id": connection_id}
        ).rowcount
        conn.execute(text("DELETE FROM instagram_imports WHERE connection_id = :id"), {"id": connection_id})
    return connection_id, single, removed
