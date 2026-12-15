"""Read-only Instagram connection of a brand (docs/instagram.md).

Authorization goes through the Meta boundary (``glowlabs.integrations.meta``):
the live Unified Login, or the built-in mock. Nothing here publishes, replies,
messages or touches ads.

* The state is random, stored only as a digest, single-use, short-lived and
  bound to the member, the organization and the brand that started it.
* The callback needs the same member's session. It learns the organization
  and brand from the state, then re-checks membership and permission.
* The access token is encrypted before it is stored and is never returned,
  logged or audited. This process's database role cannot read it back.
"""

from __future__ import annotations

import html
import urllib.parse
import uuid
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, text

from glowlabs.api.deps import DbConn, OrgContext, require_org, require_session
from glowlabs.api.errors import ApiError, not_found
from glowlabs.api.ratelimit import limit
from glowlabs.api.routes_instagram_link import client_callback
from glowlabs.api.schemas import InstagramAccountChoice
from glowlabs.api.schemas_instagram import (
    InstagramAuthorization,
    InstagramConnectionOut,
    InstagramMediaList,
    InstagramSyncSubmitted,
)
from glowlabs.db.engine import set_context
from glowlabs.domain import instagram_sync
from glowlabs.domain.permissions import role_can
from glowlabs.instagram import replacements
from glowlabs.instagram.grants import lock_brand, revoke_pending_links, stop_reads, store_grant
from glowlabs.integrations.meta.api import PERMISSION_BASIC, MetaApi, MetaError
from glowlabs.integrations.meta.mock import LABELS, SCENARIOS, get_meta
from glowlabs.jobs.queue import audit, submit_job
from glowlabs.security import new_token, token_digest

router = APIRouter(prefix="/api/v1/orgs/{org_id}/brands/{brand_id}/instagram", tags=["instagram"])
callback_router = APIRouter(prefix="/api/v1/meta", tags=["instagram"])

STATE_TTL_MINUTES = 10
_COLUMNS = (
    "id, organization_id, brand_id, status, source, ig_user_id, username, candidates, scopes,"
    " token_expires_at, token_expiry_known, profile, connected_at, disconnected_at,"
    " last_synced_at, last_sync_job_id, last_error, updated_at, connected_via_invitation"
)
# Outcomes the callback reports to the brand page, in its address.
CALLBACK_OUTCOMES = (
    "connected", "choose_account", "denied", "expired_state", "invalid_state", "forbidden",
    "missing_permission", "no_account", "failed", "not_configured",
)


def _meta(request: Request) -> MetaApi:
    meta = get_meta(request.app.state.settings)
    if meta is None:
        raise ApiError(409, "meta_not_configured", "The Instagram connection is not configured.")
    return meta


def _require_brand(ctx: OrgContext, brand_id: UUID) -> None:
    if not ctx.conn.execute(text("SELECT 1 FROM brands WHERE id = :id"), {"id": brand_id}).scalar():
        raise not_found("brand_not_found")


def _view(request: Request, row: Any | None, brand_id: UUID,
          pending: dict[str, Any] | None = None) -> dict[str, Any]:
    settings = request.app.state.settings
    base = {
        "brand_id": brand_id, "mode": settings.meta_mode, "status": "not_connected",
        "read_only": True, "ig_user_id": None, "username": None, "candidates": [], "scopes": [],
        "insights_permission": False, "token_expires_at": None, "token_expiry_known": False,
        "profile": None, "connected_at": None, "disconnected_at": None, "last_synced_at": None,
        "last_sync_job_id": None, "last_error": None, "source": None, "connected_via_invitation": False,
        "pending_replacement": pending,
    }
    if row is None:
        return base
    data = dict(row)
    return {
        **base, **{k: data[k] for k in base if k in data and k != "pending_replacement"},
        "insights_permission": "instagram_manage_insights" in (data["scopes"] or []),
        "connected_via_invitation": data.get("connected_via_invitation") is not None,
    }


def _connection(conn: Connection, brand_id: UUID) -> Any | None:
    return conn.execute(
        text(f"SELECT {_COLUMNS} FROM instagram_connections WHERE brand_id = :brand"), {"brand": brand_id}
    ).mappings().first()


def _audit(ctx_conn: Connection, *, org_id: UUID, user_id: UUID, email: str, action: str,
           connection_id: UUID | None, data: dict[str, Any]) -> None:
    audit(ctx_conn, org_id=org_id, actor_user_id=user_id, actor_label=email, action=action,
          entity_type="instagram_connection", entity_id=connection_id, data=data)


@router.get("", response_model=InstagramConnectionOut)
def get_connection(brand_id: UUID, request: Request, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("instagram:read")
    _require_brand(ctx, brand_id)
    pending = None
    if role_can(ctx.role, "instagram:connect"):
        # Expired replacements are purged when somebody who could decide looks.
        replacements.purge_expired(ctx.conn, org_id=ctx.org_id, brand_id=brand_id)
        pending = replacements.view(ctx.conn, brand_id)
    return _view(request, _connection(ctx.conn, brand_id), brand_id, pending)


@router.post("/connect", response_model=InstagramAuthorization)
def start_connection(brand_id: UUID, request: Request, ctx: OrgContext = Depends(require_org)) -> dict:
    """Create a single-use state and return the address to send the browser to."""
    ctx.require("instagram:connect")
    _require_brand(ctx, brand_id)
    meta = _meta(request)
    state = new_token()
    ctx.conn.execute(
        text("INSERT INTO meta_oauth_states (organization_id, brand_id, user_id, state_digest, expires_at)"
             " VALUES (:org, :brand, :uid, :digest, now() + make_interval(mins => :ttl))"),
        {"org": ctx.org_id, "brand": brand_id, "uid": ctx.user_id, "digest": token_digest(state),
         "ttl": STATE_TTL_MINUTES},
    )
    _audit(ctx.conn, org_id=ctx.org_id, user_id=ctx.user_id, email=ctx.email,
           action="instagram.authorization_started", connection_id=None,
           data={"brand_id": str(brand_id), "source": meta.name})
    return {"authorization_url": meta.authorization_url(state=state), "mode": meta.name,
            "expires_in_seconds": STATE_TTL_MINUTES * 60}


@router.post("/select-account", response_model=InstagramConnectionOut)
def select_account(
    brand_id: UUID, body: InstagramAccountChoice, request: Request, ctx: OrgContext = Depends(require_org)
) -> dict:
    """When the authorization covers several accounts: choose the brand's one."""
    ctx.require("instagram:connect")
    row = ctx.conn.execute(
        text(f"SELECT {_COLUMNS} FROM instagram_connections WHERE brand_id = :brand FOR UPDATE"),
        {"brand": brand_id},
    ).mappings().first()
    if row is None or row["status"] != "needs_account_choice":
        raise ApiError(409, "no_account_choice_pending", "There is no account to choose.")
    chosen = next((c for c in row["candidates"] if c.get("id") == body.ig_user_id), None)
    if chosen is None:
        raise ApiError(422, "validation_error", "That account is not part of the authorization.",
                       details=[{"field": "ig_user_id", "code": "not_authorized"}])
    ctx.conn.execute(
        text("UPDATE instagram_connections SET status = 'connected', ig_user_id = :ig,"
             " username = :username, candidates = '[]', updated_at = now() WHERE id = :id"),
        {"ig": chosen["id"], "username": chosen.get("username") or chosen["id"], "id": row["id"]},
    )
    _audit(ctx.conn, org_id=ctx.org_id, user_id=ctx.user_id, email=ctx.email,
           action="instagram.connected", connection_id=row["id"],
           data={"brand_id": str(brand_id), "source": row["source"], "ig_user_id": chosen["id"],
                 "scopes": row["scopes"], "read_only": True})
    return _view(request, _connection(ctx.conn, brand_id), brand_id)


@router.post("/sync", response_model=InstagramSyncSubmitted)
def start_sync(brand_id: UUID, request: Request, response: Response,
               ctx: OrgContext = Depends(require_org)) -> dict:
    """Queue one read of the profile and recent media. A sync that is already
    waiting or running is returned instead of queuing another."""
    ctx.require("instagram:sync")
    _meta(request)
    row = _connection(ctx.conn, brand_id)
    if row is None or row["status"] != "connected":
        raise ApiError(409, "instagram_not_connected", "Connect an Instagram account first.")
    if row["source"] != request.app.state.settings.meta_mode:
        raise ApiError(409, "meta_mode_mismatch",
                       "This connection was made in another mode. Connect again.")
    active = ctx.conn.execute(
        text("SELECT id, status FROM jobs WHERE kind = :kind AND input ->> 'connection_id' = :c"
             " AND status IN ('queued', 'running', 'retry_wait', 'cancel_requested')"
             " ORDER BY created_at DESC LIMIT 1"),
        {"kind": instagram_sync.KIND, "c": str(row["id"])},
    ).first()
    if active is not None:
        response.status_code = 200
        return {"job_id": active.id, "status": active.status, "already_running": True}
    job, _created = submit_job(
        ctx.conn, org_id=ctx.org_id, brand_id=brand_id, kind=instagram_sync.KIND,
        idempotency_key=f"instagram-sync:{uuid.uuid4().hex}", user_id=ctx.user_id,
        actor_label=ctx.email, job_input={"connection_id": str(row["id"])},
    )
    response.status_code = 201
    return {"job_id": job["id"], "status": job["status"], "already_running": False}


@router.get("/media", response_model=InstagramMediaList)
def list_media(brand_id: UUID, ctx: OrgContext = Depends(require_org),
               limit: int = Query(instagram_sync.MEDIA_LIMIT, ge=1, le=100),
               offset: int = Query(0, ge=0)) -> dict:
    ctx.require("instagram:read")
    _require_brand(ctx, brand_id)
    rows = ctx.conn.execute(
        text("SELECT id, ig_media_id, caption, media_type, media_product_type, permalink, posted_at,"
             " metrics, unavailable, source, synced_at FROM instagram_media WHERE brand_id = :brand"
             " ORDER BY posted_at DESC NULLS LAST, ig_media_id LIMIT :limit OFFSET :offset"),
        {"brand": brand_id, "limit": limit, "offset": offset},
    ).mappings().all()
    total = ctx.conn.execute(
        text("SELECT count(*) FROM instagram_media WHERE brand_id = :brand"), {"brand": brand_id}
    ).scalar_one()
    return {"items": [dict(r) for r in rows], "total": total}


@router.post("/disconnect", response_model=InstagramConnectionOut)
def disconnect(brand_id: UUID, request: Request, ctx: OrgContext = Depends(require_org)) -> dict:
    """Delete the stored token and everything that was read. Local only: Meta
    documents no call that revokes this kind of token, so the business that
    authorized the app removes it from its own connected apps (docs/instagram.md)."""
    ctx.require("instagram:connect")
    # Lock order of glowlabs.instagram.grants: brand, links, states, jobs,
    # then the connection.
    lock_brand(ctx.conn, brand_id)
    current = ctx.conn.execute(
        text("SELECT id FROM instagram_connections WHERE brand_id = :brand AND status <> 'disconnected'"),
        {"brand": brand_id},
    ).first()
    if current is None:
        raise ApiError(409, "instagram_not_connected", "There is no connection to remove.")
    revoked = revoke_pending_links(ctx.conn, brand_id, ctx.user_id)
    # An import still running stops; its rows and media go with the rest.
    stop_reads(ctx.conn, current.id, user_id=ctx.user_id, actor_label=ctx.email)
    row = ctx.conn.execute(
        text("UPDATE instagram_connections SET status = 'disconnected', token_ciphertext = NULL,"
             " token_expires_at = NULL, token_expiry_known = false, candidates = '[]',"
             " profile = NULL, disconnected_at = now(), last_error = NULL, updated_at = now()"
             " WHERE id = :id RETURNING id, source"),
        {"id": current.id},
    ).one()
    discarded = replacements.discard(ctx.conn, org_id=ctx.org_id, brand_id=brand_id, reason="disconnected",
                                     label=ctx.email, user_id=ctx.user_id)
    removed = ctx.conn.execute(
        text("DELETE FROM instagram_media WHERE connection_id = :id"), {"id": row.id}
    ).rowcount
    imports = ctx.conn.execute(
        text("DELETE FROM instagram_imports WHERE connection_id = :id"), {"id": row.id}
    ).rowcount
    _audit(ctx.conn, org_id=ctx.org_id, user_id=ctx.user_id, email=ctx.email,
           action="instagram.disconnected", connection_id=row.id,
           data={"brand_id": str(brand_id), "source": row.source, "media_deleted": removed,
                 "imports_deleted": imports, "invitations_revoked": revoked,
                 "replacement_discarded": discarded, "revoked_at_meta": False})
    return _view(request, _connection(ctx.conn, brand_id), brand_id)


# --- callback ----------------------------------------------------------------


def _back(request: Request, outcome: str, brand_id: UUID | None = None) -> RedirectResponse:
    base = request.app.state.settings.web_base_url
    path = f"/brands/{brand_id}" if brand_id else "/brands"
    return RedirectResponse(f"{base}{path}?instagram={outcome}", status_code=303)


@callback_router.get("/oauth/callback", include_in_schema=False,
                     dependencies=[Depends(limit("callback"))])
def oauth_callback(
    request: Request, conn: Connection = DbConn, state: str | None = None, code: str | None = None,
    error: str | None = None,
) -> Response:
    """Where Meta (or the mock) sends the browser back. Always answers with a
    redirect to GlowLabs' own pages; the outcome is one word in the address.
    A state started from a client connection link takes the client path,
    which never uses a member session (even when the browser has one)."""
    client = client_callback(request, conn, state=state, code=code, error=error)
    if client is not None:
        return client
    try:
        auth = require_session(request, conn, None)
    except ApiError:
        return RedirectResponse(f"{request.app.state.settings.web_base_url}/login", status_code=303)
    meta = get_meta(request.app.state.settings)
    if meta is None:
        return _back(request, "not_configured")
    if not state or len(state) > 200:
        return _back(request, "invalid_state")

    # Burn the state first, whatever happens next. Only the member who created
    # it can see the row at all (row-level security by user).
    row = conn.execute(
        text("UPDATE meta_oauth_states SET consumed_at = now()"
             " WHERE state_digest = :digest AND consumed_at IS NULL"
             " RETURNING organization_id, brand_id, expires_at"),
        {"digest": token_digest(state)},
    ).first()
    if row is None:
        return _back(request, "invalid_state")
    org_id, brand_id = row.organization_id, row.brand_id
    if row.expires_at <= datetime.now(UTC):
        return _back(request, "expired_state", brand_id)

    role = conn.execute(
        text("SELECT role FROM memberships WHERE organization_id = :o AND user_id = :u"
             " AND status = 'active'"),
        {"o": org_id, "u": auth.user_id},
    ).scalar()
    if role is None or not role_can(role, "instagram:connect"):
        return _back(request, "forbidden")
    set_context(conn, user_id=auth.user_id, org_id=org_id)
    if not conn.execute(text("SELECT 1 FROM brands WHERE id = :id"), {"id": brand_id}).scalar():
        return _back(request, "invalid_state")

    def note(action: str, connection_id: UUID | None, data: dict[str, Any]) -> None:
        _audit(conn, org_id=org_id, user_id=auth.user_id, email=auth.email, action=action,
               connection_id=connection_id, data={"brand_id": str(brand_id), "source": meta.name, **data})

    if error or not code:
        note("instagram.consent_denied", None, {"reason": (error or "no_code")[:60]})
        return _back(request, "denied", brand_id)
    try:
        grant = meta.exchange_code(code)
        if PERMISSION_BASIC not in grant.scopes:
            note("instagram.connection_failed", None, {"reason": "missing_permission"})
            return _back(request, "missing_permission", brand_id)
        accounts = meta.list_accounts(grant.access_token)
    except MetaError as exc:
        note("instagram.connection_failed", None, {"reason": exc.code})
        return _back(request, "failed", brand_id)
    if not accounts:
        note("instagram.connection_failed", None, {"reason": "no_account"})
        return _back(request, "no_account", brand_id)

    # The member's own authorization wins over what clients may still do:
    # the brand's pending links are revoked and a waiting replacement goes.
    lock_brand(conn, brand_id)
    revoked = revoke_pending_links(conn, brand_id, auth.user_id)
    discarded = replacements.discard(conn, org_id=org_id, brand_id=brand_id, reason="member_authorized",
                                     label=auth.email, user_id=auth.user_id)
    connection_id, single, removed = store_grant(
        conn, token_key=request.app.state.settings.meta_token_key, source=meta.name, org_id=org_id,
        brand_id=brand_id, grant=grant, accounts=accounts, connected_by=auth.user_id, via_invitation=None,
        actor_label=auth.email)
    extra = {"invitations_revoked": revoked, "replacement_discarded": discarded, "media_deleted": removed}
    if single:
        note("instagram.connected", connection_id,
             {"ig_user_id": single["id"], "scopes": list(grant.scopes), "read_only": True, **extra})
        return _back(request, "connected", brand_id)
    note("instagram.account_choice_needed", connection_id, {"accounts": len(accounts), **extra})
    return _back(request, "choose_account", brand_id)


@callback_router.get("/mock/dialog", include_in_schema=False, response_class=HTMLResponse)
def mock_dialog(request: Request, state: str = "") -> Response:
    """The mock's stand-in for Meta's consent screen. Exists only in mock mode
    and says what it is; it asks for nothing and stores nothing."""
    settings = request.app.state.settings
    if settings.meta_mode != "mock":
        raise not_found("not_found")
    callback = settings.meta_callback_url

    def link(label: str, params: dict[str, str], element_id: str) -> str:
        query = urllib.parse.urlencode({**params, "state": state[:200]})
        return (f'<p><a id="{element_id}" href="{html.escape(callback + "?" + query, quote=True)}">'
                f"{html.escape(label)}</a></p>")

    links = "".join(link(LABELS[name], {"code": f"mock-code-{name}"}, f"mock-allow-{name}")
                    for name in SCENARIOS)
    links += link("Deny", {"error": "access_denied", "error_reason": "user_denied"}, "mock-deny")
    return HTMLResponse(
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<title>MOCK authorization - GlowLabs</title></head><body>"
        "<h1>MOCK authorization screen</h1>"
        "<p id=\"mock-notice\"><strong>This is not Meta and not Instagram.</strong> It is a stand-in"
        " inside GlowLabs for tests and demos. Nothing is sent anywhere and no real account is"
        " involved. Choose what the pretend account owner answers:</p>"
        f"{links}</body></html>"
    )
