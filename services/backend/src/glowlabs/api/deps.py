"""Request dependencies: one transaction per request, session authentication,
CSRF protection, tenant context and permission checks.

Order matters and is enforced by the dependency chain:
connection -> session (sets app.user_id) -> membership (sets app.org_id) ->
permission. A handler cannot reach tenant data without passing all of them.
"""

from __future__ import annotations

import hmac
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import Connection, text

from glowlabs.api.errors import ApiError
from glowlabs.db.engine import set_context
from glowlabs.domain.permissions import role_can
from glowlabs.security import token_digest

SESSION_COOKIE = "glowlabs_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class AuthContext:
    conn: Connection
    user_id: UUID
    session_id: UUID
    csrf_token: str
    email: str


@dataclass
class OrgContext:
    conn: Connection
    user_id: UUID
    email: str
    org_id: UUID
    role: str

    def require(self, permission: str) -> None:
        if not role_can(self.role, permission):
            raise ApiError(403, "forbidden", "Your role does not allow this action.")


def get_conn(request: Request) -> Iterator[Connection]:
    """Commit on success, roll back on any error.

    Always use through ``DbConn`` below: ``scope="function"`` makes FastAPI
    finish this dependency (the COMMIT) before the response is sent. With the
    default scope the commit happens after the client already has the response,
    and its next request can miss the data it just wrote.
    """
    with request.app.state.engine.begin() as conn:
        yield conn


DbConn = Depends(get_conn, scope="function")


def check_origin(request: Request) -> None:
    """Reject cross-site state-changing requests. Browsers always send Origin on
    unsafe cross-origin requests; when present it must be an allowed origin."""
    if request.method in SAFE_METHODS:
        return
    origin = request.headers.get("origin")
    if origin is not None and origin not in request.app.state.settings.origins:
        raise ApiError(403, "origin_not_allowed", "Request origin is not allowed.")


def require_session(
    request: Request,
    conn: Connection = DbConn,
    _: None = Depends(check_origin),
) -> AuthContext:
    token = request.cookies.get(SESSION_COOKIE)
    unauthenticated = ApiError(401, "unauthenticated", "Sign in to continue.")
    if not token:
        raise unauthenticated
    row = conn.execute(
        text("SELECT * FROM auth_find_session(:h)"), {"h": token_digest(token)}
    ).first()
    if (
        row is None
        or row.revoked_at is not None
        or row.expires_at <= datetime.now(UTC)
        or not row.user_active
    ):
        raise unauthenticated

    if request.method not in SAFE_METHODS:
        sent = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(sent, row.csrf_token):
            raise ApiError(403, "csrf_failed", "Missing or invalid CSRF token.")

    set_context(conn, user_id=row.user_id)
    email = conn.execute(text("SELECT email FROM users WHERE id = :u"), {"u": row.user_id}).scalar_one()
    return AuthContext(
        conn=conn,
        user_id=row.user_id,
        session_id=row.session_id,
        csrf_token=row.csrf_token,
        email=email,
    )


def require_org(org_id: UUID, auth: AuthContext = Depends(require_session)) -> OrgContext:
    """Verify membership server-side, then enter the tenant context. A non-member
    gets the same 404 as for an organization that does not exist."""
    role = auth.conn.execute(
        # Checked on every request: a revoked membership ends access at once,
        # whatever sessions the user still holds.
        text("SELECT role FROM memberships WHERE organization_id = :o AND user_id = :u"
             " AND status = 'active'"),
        {"o": org_id, "u": auth.user_id},
    ).scalar()
    if role is None:
        raise ApiError(404, "organization_not_found", "Organization not found.")
    set_context(auth.conn, user_id=auth.user_id, org_id=org_id)
    return OrgContext(
        conn=auth.conn, user_id=auth.user_id, email=auth.email, org_id=org_id, role=role
    )
