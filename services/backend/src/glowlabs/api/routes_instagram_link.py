"""Client connection links (docs/instagram.md).

An agency member creates a link for one brand; the client, who has no
GlowLabs account, opens it and authorizes the brand's Instagram account from
their own browser. Read-only, like every Instagram path.

* The link's secret is random, shown once, stored only as a digest, and sits
  in the address fragment so it never reaches a server log or a Referer.
* Every authorization started from a link gets its own single-use,
  short-lived state, bound to the link and to the browser that started it
  (digest of the ``glowlabs_connect`` cookie). No member session is needed
  or used on this path, even when the browser holds one.
* The link is used up by the first authorization that completes; a denial or
  a failure leaves it usable until it expires or is revoked.
"""

from __future__ import annotations

import hmac
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import Connection, text

from glowlabs.api.deps import DbConn, OrgContext, check_origin, require_org
from glowlabs.api.errors import ApiError, not_found
from glowlabs.api.schemas import InstagramLinkCreate, InstagramLinkToken
from glowlabs.api.schemas_instagram import (
    InstagramAuthorization,
    InstagramLinkCreated,
    InstagramLinkInfo,
    InstagramLinkList,
    InstagramLinkOut,
    InstagramLinkResult,
)
from glowlabs.db.engine import set_context
from glowlabs.instagram.grants import store_grant
from glowlabs.integrations.meta.api import PERMISSION_BASIC, PERMISSION_INSIGHTS, MetaError
from glowlabs.integrations.meta.mock import get_meta
from glowlabs.jobs.queue import audit
from glowlabs.security import new_token, token_digest

router = APIRouter(prefix="/api/v1/orgs/{org_id}/brands/{brand_id}/instagram", tags=["instagram"])
public_router = APIRouter(prefix="/api/v1/meta", tags=["instagram"])

CONNECT_COOKIE = "glowlabs_connect"
COOKIE_MAX_AGE = 3600
STATE_TTL_MINUTES = 10
MAX_PENDING = 5
LIST_LIMIT = 20
ACTOR = "client-link"
PERMISSIONS = [PERMISSION_BASIC, PERMISSION_INSIGHTS]
_LINK_COLUMNS = ("id, created_at, expires_at, opened_at, used_at, revoked_at, last_outcome,"
                 " last_outcome_at")


def link_status(row: Any, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    if row["revoked_at"] is not None:
        return "revoked"
    if row["used_at"] is not None:
        return "used"
    if row["expires_at"] <= now:
        return "expired"
    return "pending"


def _view(row: Any) -> dict[str, Any]:
    return {**{k: row[k] for k in _LINK_COLUMNS.replace(" ", "").split(",")}, "status": link_status(row)}


def _require_brand(ctx: OrgContext, brand_id: UUID) -> None:
    if not ctx.conn.execute(text("SELECT 1 FROM brands WHERE id = :id"), {"id": brand_id}).scalar():
        raise not_found("brand_not_found")


def _audit(conn: Connection, *, org_id: UUID, action: str, data: dict[str, Any],
           user_id: UUID | None = None, label: str = ACTOR, entity_id: UUID | None = None) -> None:
    audit(conn, org_id=org_id, actor_user_id=user_id, actor_label=label, action=action,
          entity_type="instagram_invitation", entity_id=entity_id, data=data)


# --- agency side ---------------------------------------------------------------------


@router.post("/invitations", status_code=201, response_model=InstagramLinkCreated)
def create_link(brand_id: UUID, request: Request, body: InstagramLinkCreate | None = None,
                ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("instagram:connect")
    _require_brand(ctx, brand_id)
    settings = request.app.state.settings
    if get_meta(settings) is None:
        raise ApiError(409, "meta_not_configured", "The Instagram connection is not configured.")
    hours = (body or InstagramLinkCreate()).expires_in_hours
    pending = ctx.conn.execute(
        text("SELECT count(*) FROM instagram_invitations WHERE brand_id = :brand AND revoked_at IS NULL"
             " AND used_at IS NULL AND expires_at > now()"), {"brand": brand_id},
    ).scalar_one()
    if pending >= MAX_PENDING:
        raise ApiError(409, "too_many_invitations",
                       f"This brand already has {MAX_PENDING} pending links. Revoke one first.")
    secret = new_token()
    row = ctx.conn.execute(
        text("INSERT INTO instagram_invitations (organization_id, brand_id, token_digest, created_by,"
             " expires_at) VALUES (:org, :brand, :digest, :uid, now() + make_interval(hours => :hours))"
             " RETURNING id, created_at, expires_at"),
        {"org": ctx.org_id, "brand": brand_id, "digest": token_digest(secret), "uid": ctx.user_id,
         "hours": hours},
    ).mappings().one()
    _audit(ctx.conn, org_id=ctx.org_id, user_id=ctx.user_id, label=ctx.email,
           action="instagram.invitation_created", entity_id=row["id"],
           data={"brand_id": str(brand_id), "invitation_id": str(row["id"]),
                 "expires_at": row["expires_at"].isoformat()})
    return {"id": row["id"], "status": "pending", "url": f"{settings.web_base_url}/connect#{secret}",
            "expires_at": row["expires_at"], "created_at": row["created_at"]}


@router.get("/invitations", response_model=InstagramLinkList)
def list_links(brand_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("instagram:read")
    _require_brand(ctx, brand_id)
    rows = ctx.conn.execute(
        text(f"SELECT {_LINK_COLUMNS} FROM instagram_invitations WHERE brand_id = :brand"
             " ORDER BY created_at DESC, id LIMIT :limit"), {"brand": brand_id, "limit": LIST_LIMIT},
    ).mappings().all()
    return {"items": [_view(r) for r in rows]}


@router.post("/invitations/{invitation_id}/revoke", response_model=InstagramLinkOut)
def revoke_link(brand_id: UUID, invitation_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("instagram:connect")
    row = ctx.conn.execute(
        text(f"SELECT {_LINK_COLUMNS} FROM instagram_invitations WHERE id = :id AND brand_id = :brand"
             " FOR UPDATE"), {"id": invitation_id, "brand": brand_id},
    ).mappings().first()
    if row is None:
        raise not_found("invitation_not_found")
    if link_status(row) != "pending":
        raise ApiError(409, "invitation_not_pending", "Only a pending link can be revoked.")
    ctx.conn.execute(
        text("UPDATE instagram_invitation_states SET consumed_at = now(), outcome = 'link_revoked'"
             " WHERE invitation_id = :id AND consumed_at IS NULL"), {"id": invitation_id},
    )
    row = ctx.conn.execute(
        text(f"UPDATE instagram_invitations SET revoked_at = now(), revoked_by = :uid WHERE id = :id"
             f" RETURNING {_LINK_COLUMNS}"), {"uid": ctx.user_id, "id": invitation_id},
    ).mappings().one()
    _audit(ctx.conn, org_id=ctx.org_id, user_id=ctx.user_id, label=ctx.email,
           action="instagram.invitation_revoked", entity_id=invitation_id,
           data={"brand_id": str(brand_id), "invitation_id": str(invitation_id)})
    return _view(row)


# --- client side (no session) ------------------------------------------------------------


def _find(conn: Connection, token: str) -> Any | None:
    return conn.execute(text("SELECT * FROM instagram_invitation_find(:d)"),
                        {"d": token_digest(token)}).mappings().first()


@public_router.post("/client-link/inspect", response_model=InstagramLinkInfo,
                    response_model_exclude_unset=True)
def inspect_link(body: InstagramLinkToken, request: Request, conn: Connection = DbConn,
                 _: None = Depends(check_origin)) -> dict:
    """What the client's page shows before anything happens. An unknown link
    learns nothing but ``invalid``."""
    found = _find(conn, body.token)
    if found is None:
        return {"status": "invalid"}
    set_context(conn, org_id=found["organization_id"])
    conn.execute(text("UPDATE instagram_invitations SET opened_at = coalesce(opened_at, now())"
                      " WHERE id = :id"), {"id": found["invitation_id"]})
    meta = get_meta(request.app.state.settings)
    return {"status": link_status(found), "organization_name": found["organization_name"],
            "brand_name": found["brand_name"], "expires_at": found["expires_at"],
            "mode": meta.name if meta is not None else None, "read_only": True,
            "permissions": list(PERMISSIONS)}


@public_router.post("/client-link/start", response_model=InstagramAuthorization)
def start_from_link(body: InstagramLinkToken, request: Request, response: Response,
                    conn: Connection = DbConn, _: None = Depends(check_origin)) -> dict:
    found = _find(conn, body.token)
    if found is None:
        raise not_found("invitation_not_found")
    status = link_status(found)
    if status != "pending":
        raise ApiError(409, f"invitation_{status}", f"This link is {status}.")
    settings = request.app.state.settings
    meta = get_meta(settings)
    if meta is None:
        raise ApiError(409, "meta_not_configured", "The Instagram connection is not configured.")
    org_id = found["organization_id"]
    set_context(conn, org_id=org_id)
    # A browser that already has the cookie keeps it, so its result page
    # still works after a retry.
    browser = request.cookies.get(CONNECT_COOKIE) or ""
    if not 20 <= len(browser) <= 200:
        browser = new_token()
    state = new_token()
    conn.execute(
        text("INSERT INTO instagram_invitation_states (organization_id, invitation_id, state_digest,"
             " browser_digest, expires_at) VALUES (:org, :inv, :state, :browser,"
             " now() + make_interval(mins => :ttl))"),
        {"org": org_id, "inv": found["invitation_id"], "state": token_digest(state),
         "browser": token_digest(browser), "ttl": STATE_TTL_MINUTES},
    )
    _audit(conn, org_id=org_id, action="instagram.client_authorization_started",
           entity_id=found["invitation_id"],
           data={"invitation_id": str(found["invitation_id"]), "brand_id": str(found["brand_id"]),
                 "source": meta.name})
    response.set_cookie(CONNECT_COOKIE, browser, max_age=COOKIE_MAX_AGE, path="/api/v1/meta",
                        httponly=True, samesite="lax", secure=settings.cookie_secure)
    return {"authorization_url": meta.authorization_url(state=state), "mode": meta.name,
            "expires_in_seconds": STATE_TTL_MINUTES * 60}


@public_router.get("/client-link/result", response_model=InstagramLinkResult,
                   response_model_exclude_unset=True)
def link_result(request: Request, conn: Connection = DbConn) -> dict:
    browser = request.cookies.get(CONNECT_COOKIE)
    if not browser or len(browser) > 200:
        return {"outcome": "none"}
    found = conn.execute(text("SELECT * FROM instagram_client_result_find(:d)"),
                         {"d": token_digest(browser)}).mappings().first()
    if found is None:
        return {"outcome": "none"}
    set_context(conn, org_id=found["organization_id"])
    row = conn.execute(
        text("SELECT s.outcome, s.consumed_at, i.id AS invitation_id, i.expires_at, i.revoked_at,"
             " i.used_at, i.brand_id, b.name AS brand_name, o.name AS organization_name"
             " FROM instagram_invitation_states s"
             " JOIN instagram_invitations i ON i.id = s.invitation_id"
             " JOIN brands b ON b.id = i.brand_id JOIN organizations o ON o.id = i.organization_id"
             " WHERE s.id = :id"), {"id": found["state_id"]},
    ).mappings().first()
    if row is None:
        return {"outcome": "none"}
    outcome = row["outcome"] or ("pending" if row["consumed_at"] is None else "none")
    result: dict[str, Any] = {
        "outcome": outcome, "organization_name": row["organization_name"],
        "brand_name": row["brand_name"], "username": None, "accounts": [],
        "connection_status": None, "read_only": True, "can_retry": link_status(row) == "pending",
    }
    connection = conn.execute(
        text("SELECT status, username, candidates, connected_via_invitation FROM instagram_connections"
             " WHERE brand_id = :brand"), {"brand": row["brand_id"]},
    ).mappings().first()
    # Shown only when the connection was made through this very link.
    if connection is not None and connection["connected_via_invitation"] == row["invitation_id"]:
        result["username"] = connection["username"]
        result["connection_status"] = connection["status"]
        if outcome == "choose_account":
            result["accounts"] = [c.get("username") or c.get("id") for c in connection["candidates"] or []]
    return result


# --- callback, client path ------------------------------------------------------------------


def _result_page(request: Request, outcome: str) -> RedirectResponse:
    base = request.app.state.settings.web_base_url
    return RedirectResponse(f"{base}/connect/result?outcome={outcome}", status_code=303)


def client_callback(request: Request, conn: Connection, *, state: str | None, code: str | None,
                    error: str | None) -> Response | None:
    """The callback for a state that a client link started; ``None`` when the
    state is not one (the member path handles it then)."""
    if not state or len(state) > 200:
        return None
    found = conn.execute(text("SELECT * FROM instagram_client_state_find(:d)"),
                         {"d": token_digest(state)}).mappings().first()
    if found is None:
        return None
    org_id, invitation_id = found["organization_id"], found["invitation_id"]
    set_context(conn, org_id=org_id)
    # 1. Burn the state first, whatever happens next. A replay finds nothing
    #    to burn and changes nothing.
    burnt = conn.execute(
        text("UPDATE instagram_invitation_states SET consumed_at = now()"
             " WHERE id = :id AND consumed_at IS NULL RETURNING expires_at, browser_digest"),
        {"id": found["state_id"]},
    ).first()
    if burnt is None:
        return _result_page(request, "invalid_state")
    invitation = conn.execute(
        text("SELECT id, brand_id, expires_at, revoked_at, used_at FROM instagram_invitations"
             " WHERE id = :id FOR UPDATE"), {"id": invitation_id},
    ).mappings().one()
    brand_id = invitation["brand_id"]
    meta = get_meta(request.app.state.settings)

    def finish(outcome: str, action: str, data: dict[str, Any], redirect: str | None = None) -> Response:
        conn.execute(text("UPDATE instagram_invitation_states SET outcome = :o WHERE id = :id"),
                     {"o": outcome, "id": found["state_id"]})
        conn.execute(text("UPDATE instagram_invitations SET last_outcome = :o, last_outcome_at = now()"
                          " WHERE id = :id"), {"o": outcome, "id": invitation_id})
        _audit(conn, org_id=org_id, action=action, entity_id=invitation_id,
               data={"invitation_id": str(invitation_id), "brand_id": str(brand_id),
                     "source": meta.name if meta is not None else None, "outcome": outcome, **data})
        return _result_page(request, redirect or outcome)

    rejected = "instagram.client_authorization_rejected"
    # 2. The callback must come from the browser that started it.
    cookie = request.cookies.get(CONNECT_COOKIE) or ""
    if not cookie or not hmac.compare_digest(token_digest(cookie), burnt.browser_digest):
        return finish("wrong_browser", rejected, {}, redirect="invalid_state")
    if burnt.expires_at <= datetime.now(UTC):
        return finish("expired_state", rejected, {})
    status = link_status(invitation)
    if status != "pending":
        return finish(f"link_{status}", rejected, {})
    if meta is None:
        return finish("not_configured", "instagram.connection_failed", {"reason": "not_configured"})
    if error or not code:
        return finish("denied", "instagram.consent_denied", {"reason": (error or "no_code")[:60]})
    try:
        grant = meta.exchange_code(code)
        if PERMISSION_BASIC not in grant.scopes:
            return finish("missing_permission", "instagram.connection_failed",
                          {"reason": "missing_permission"})
        accounts = meta.list_accounts(grant.access_token)
    except MetaError as exc:
        return finish("failed", "instagram.connection_failed", {"reason": exc.code})
    if not accounts:
        return finish("no_account", "instagram.connection_failed", {"reason": "no_account"})

    connection_id, single, removed = store_grant(
        conn, token_key=request.app.state.settings.meta_token_key, source=meta.name, org_id=org_id,
        brand_id=brand_id, grant=grant, accounts=accounts, connected_by=None, via_invitation=invitation_id)
    conn.execute(text("UPDATE instagram_invitations SET used_at = now(), connection_id = :c WHERE id = :id"),
                 {"c": connection_id, "id": invitation_id})
    conn.execute(
        text("UPDATE instagram_invitation_states SET consumed_at = now(), outcome = 'link_used'"
             " WHERE invitation_id = :id AND consumed_at IS NULL AND id <> :state"),
        {"id": invitation_id, "state": found["state_id"]},
    )
    if single:
        return finish("connected", "instagram.connected",
                      {"connection_id": str(connection_id), "ig_user_id": single["id"],
                       "scopes": list(grant.scopes), "read_only": True, "media_deleted": removed})
    return finish("choose_account", "instagram.account_choice_needed",
                  {"connection_id": str(connection_id), "accounts": len(accounts)})
