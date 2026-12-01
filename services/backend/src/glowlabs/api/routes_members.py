"""Members and invitations of an organization, and acceptance of an invitation.

Every change is made by a database function that takes the actor from the
tenant context, re-checks the actor's role under a lock and writes the audit
event (migration 0010). The permission checks here give the early, readable
answer; they are not what the rules rest on.

Invitation tokens are shown once, when created, for manual delivery. Only
their SHA-256 digest is stored, and a token never appears in a URL path, a
query string, a log line or an audit event.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from glowlabs.api.deps import AuthContext, DbConn, OrgContext, check_origin, require_org, require_session
from glowlabs.api.errors import ApiError
from glowlabs.api.schemas import InvitationCreate, InvitationRegister, InvitationToken, MemberUpdate
from glowlabs.api.schemas_out import (
    InvitationAccepted,
    InvitationCreated,
    InvitationList,
    InvitationOut,
    InvitationPreview,
    MemberList,
    MemberOut,
    Ok,
)
from glowlabs.domain import accounts
from glowlabs.security import hash_password, new_token, token_digest

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["members"])
public_router = APIRouter(prefix="/api/v1/invitations", tags=["invitations"])

_INVITATION_COLUMNS = (
    "id, email, role, status, expires_at, created_at, accepted_at, revoked_at"
)


def _member(row: dict, ctx: OrgContext) -> dict:
    return {
        **row,
        "is_self": row["user_id"] == ctx.user_id,
        "assignable_roles": accounts.assignable_roles(ctx.role, row["role"]),
    }


def _members(ctx: OrgContext) -> list[dict]:
    rows = accounts.call(ctx.conn, "SELECT * FROM org_members_list()", {})
    return [_member(row, ctx) for row in rows]


def _invitation(row: dict) -> dict:
    expired = row["status"] == "pending" and row["expires_at"] <= datetime.now(UTC)
    return {**row, "status": "expired" if expired else row["status"]}


@router.get("/members", response_model=MemberList)
def list_members(ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("member:read")
    return {"items": _members(ctx), "invitable_roles": accounts.assignable_roles(ctx.role, None)}


@router.patch("/members/{user_id}", response_model=MemberOut)
def update_member(user_id: UUID, body: MemberUpdate, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("member:manage")
    if body.role is None and body.status is None:
        raise ApiError(422, "validation_error", "No fields to update.",
                       details=[{"field": "", "code": "no_changes"}])
    # Read first: after the change the caller may no longer be allowed to
    # list members (an owner who stepped down).
    before = next((m for m in _members(ctx) if m["user_id"] == user_id), None)
    if before is None:
        raise accounts.refusal("member_not_found")
    result = accounts.call(
        ctx.conn, "SELECT * FROM membership_change(:user, :role, :status)",
        {"user": user_id, "role": body.role, "status": body.status},
    )[0]
    actor_role = result["role"] if before["is_self"] else ctx.role
    return {
        **before,
        "role": result["role"],
        "status": result["status"],
        "updated_at": datetime.now(UTC) if result["changed"] else before["updated_at"],
        "assignable_roles": (
            accounts.assignable_roles(actor_role, result["role"])
            if not before["is_self"] or result["status"] == "active" else []
        ),
    }


@router.get("/invitations", response_model=InvitationList)
def list_invitations(ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("member:manage")
    rows = ctx.conn.execute(
        text(f"SELECT {_INVITATION_COLUMNS} FROM invitations ORDER BY created_at DESC, id LIMIT 200")
    ).mappings().all()
    return {"items": [_invitation(dict(row)) for row in rows]}


@router.post("/invitations", status_code=201, response_model=InvitationCreated)
def create_invitation(
    body: InvitationCreate, request: Request, ctx: OrgContext = Depends(require_org)
) -> dict:
    """Create a single-use, expiring invitation. Nothing is sent to anyone:
    the token in the answer is for the administrator to deliver by hand. An
    open invitation for the same address is replaced."""
    ctx.require("member:manage")
    token = new_token()
    created = accounts.call(
        ctx.conn, "SELECT * FROM invitation_create(:email, :role, :hash, :ttl)",
        {"email": body.email.lower(), "role": body.role, "hash": token_digest(token),
         "ttl": request.app.state.settings.invitation_ttl_hours},
    )[0]
    row = ctx.conn.execute(
        text(f"SELECT {_INVITATION_COLUMNS} FROM invitations WHERE id = :id"), {"id": created["id"]}
    ).mappings().one()
    return {**_invitation(dict(row)), "token": token}


@router.post("/invitations/{invitation_id}/revoke", response_model=InvitationOut)
def revoke_invitation(invitation_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("member:manage")
    accounts.call(ctx.conn, "SELECT invitation_revoke(:id)", {"id": invitation_id})
    row = ctx.conn.execute(
        text(f"SELECT {_INVITATION_COLUMNS} FROM invitations WHERE id = :id"), {"id": invitation_id}
    ).mappings().one()
    return _invitation(dict(row))


# --- Acceptance: the holder of a token ---------------------------------------


def _preview(conn: Connection, token: str) -> dict:
    row = conn.execute(
        text("SELECT * FROM invitation_lookup(:hash)"), {"hash": token_digest(token)}
    ).mappings().first()
    if row is None:
        raise accounts.refusal("invitation_invalid")
    if row["state"] != "pending":
        raise accounts.refusal(
            {"accepted": "invitation_used", "revoked": "invitation_revoked",
             "expired": "invitation_expired"}[row["state"]]
        )
    return dict(row)


@public_router.post("/lookup", response_model=InvitationPreview)
def lookup_invitation(
    body: InvitationToken, conn: Connection = DbConn, _: None = Depends(check_origin)
) -> dict:
    """What an invitation offers. The token travels in the body, never in the
    address. Needs no session: the token is the credential."""
    return _preview(conn, body.token)


@public_router.post("/accept", response_model=InvitationAccepted)
def accept_invitation(body: InvitationToken, auth: AuthContext = Depends(require_session)) -> dict:
    """Accept as the signed-in user. The invitation must be for this account's
    e-mail address; the account's password is not involved and not changed."""
    accepted = accounts.call(
        auth.conn, "SELECT * FROM invitation_accept_existing(:hash)",
        {"hash": token_digest(body.token)},
    )[0]
    return {"ok": True, **accepted}


@public_router.post("/register", status_code=201, response_model=Ok)
def register_from_invitation(
    body: InvitationRegister, conn: Connection = DbConn, _: None = Depends(check_origin)
) -> dict:
    """Create the invited person's account with a password of their own
    choosing. Only possible while no account has that e-mail address: an
    existing account signs in and accepts, so this can never reset a password.
    The new user signs in afterwards; no session is created here."""
    preview = _preview(conn, body.token)
    if preview["account_exists"]:
        raise accounts.refusal("account_exists")
    try:
        accounts.call(
            conn, "SELECT invitation_accept_new(:hash, :name, :password_hash)",
            {"hash": token_digest(body.token), "name": body.display_name,
             "password_hash": hash_password(body.password)},
        )
    except IntegrityError:
        # Two invitations for the same new address accepted at the same moment.
        raise accounts.refusal("account_exists") from None
    return {"ok": True}
