"""Login, logout and session introspection."""

from __future__ import annotations

import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import Connection, text

from glowlabs.api.deps import SESSION_COOKIE, AuthContext, DbConn, check_origin, require_session
from glowlabs.api.errors import ApiError
from glowlabs.api.schemas import LoginRequest, PasswordChange
from glowlabs.db.engine import set_context
from glowlabs.api.schemas_out import LogoutAllResult, MeOut, Ok
from glowlabs.domain import accounts
from glowlabs.domain.permissions import permissions_for
from glowlabs.security import hash_password, new_token, token_digest, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class LoginThrottle:
    """Per-e-mail failed-login limiter. In-memory: resets on API restart and is
    per process, which is adequate for a single loopback instance. Revisit
    before remote access is enabled."""

    def __init__(self, max_failures: int = 5, window_seconds: int = 300) -> None:
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        entries = self._failures[key]
        while entries and now - entries[0] > self.window:
            entries.popleft()
        return entries

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._prune(key, time.monotonic())) >= self.max_failures

    def record_failure(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune(key, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


def _me_payload(conn: Connection, auth_user_id, csrf_token: str) -> dict:
    user = conn.execute(
        text("SELECT id, email, display_name FROM users WHERE id = :u"), {"u": auth_user_id}
    ).mappings().one()
    memberships = conn.execute(
        text(
            "SELECT m.organization_id, o.name AS organization_name, o.slug AS organization_slug,"
            " m.role FROM memberships m JOIN organizations o ON o.id = m.organization_id"
            " WHERE m.user_id = :u AND m.status = 'active' ORDER BY o.name"
        ),
        {"u": auth_user_id},
    ).mappings().all()
    return {
        "user": dict(user),
        "csrf_token": csrf_token,
        "memberships": [{**dict(m), "permissions": permissions_for(m["role"])} for m in memberships],
    }


@router.post("/login", response_model=MeOut)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    conn: Connection = DbConn,
    _: None = Depends(check_origin),
) -> dict:
    settings = request.app.state.settings
    throttle: LoginThrottle = request.app.state.login_throttle
    email = body.email.lower()
    if throttle.blocked(email):
        raise ApiError(429, "too_many_attempts", "Too many failed sign-in attempts.", retryable=True)

    found = conn.execute(text("SELECT * FROM auth_find_user(:e)"), {"e": email}).first()
    password_ok = verify_password(found.password_hash if found else None, body.password)
    if not (found and password_ok and found.is_active):
        throttle.record_failure(email)
        # Same answer whether the e-mail exists or not.
        raise ApiError(401, "invalid_credentials", "Invalid e-mail or password.")
    throttle.reset(email)

    token = new_token()
    csrf_token = secrets.token_urlsafe(24)
    set_context(conn, user_id=found.user_id)
    # The database issues the session, and only if the hash verified above is
    # still the stored one (it locks the user's row for the comparison). A
    # password change that committed while the password was being verified
    # therefore leaves this login without a session, and one that commits
    # afterwards revokes it. The runtime role cannot insert sessions itself.
    try:
        accounts.call(
            conn, "SELECT auth_issue_session(:u, :verified, :h, :c, :ttl)",
            {"u": found.user_id, "verified": found.password_hash, "h": token_digest(token),
             "c": csrf_token, "ttl": settings.session_ttl_hours},
        )
    except ApiError:
        # Same answer as for a wrong password: by now it is one.
        throttle.record_failure(email)
        raise
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    return _me_payload(conn, found.user_id, csrf_token)


@router.get("/me", response_model=MeOut)
def me(auth: AuthContext = Depends(require_session)) -> dict:
    return _me_payload(auth.conn, auth.user_id, auth.csrf_token)


@router.post("/logout", response_model=Ok)
def logout(response: Response, auth: AuthContext = Depends(require_session)) -> dict:
    """Revoke server-side; the cookie alone is not what ends the session."""
    auth.conn.execute(
        text("UPDATE sessions SET revoked_at = now() WHERE id = :s AND revoked_at IS NULL"),
        {"s": auth.session_id},
    )
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.post("/logout-all", response_model=LogoutAllResult)
def logout_all(response: Response, auth: AuthContext = Depends(require_session)) -> dict:
    """Revoke every session of the current user."""
    revoked = auth.conn.execute(
        text("UPDATE sessions SET revoked_at = now() WHERE user_id = :u AND revoked_at IS NULL"),
        {"u": auth.user_id},
    ).rowcount
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True, "revoked_sessions": revoked}


@router.post("/password", response_model=LogoutAllResult)
def change_password(
    body: PasswordChange,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(require_session),
) -> dict:
    """Change the signed-in user's own password. Needs the current password;
    on success every session of the user ends, this one included."""
    throttle: LoginThrottle = request.app.state.password_throttle
    key = str(auth.user_id)
    if throttle.blocked(key):
        raise ApiError(429, "too_many_attempts", "Too many failed attempts.", retryable=True)
    # Own row only: RLS shows a user nothing but itself.
    current_hash = auth.conn.execute(
        text("SELECT password_hash FROM users WHERE id = :u"), {"u": auth.user_id}
    ).scalar_one()
    if not verify_password(current_hash, body.current_password):
        throttle.record_failure(key)
        raise ApiError(
            403, "current_password_incorrect", "The current password is not correct.",
            details=[{"field": "current_password", "code": "incorrect"}],
        )
    throttle.reset(key)
    if body.new_password == body.current_password:
        raise ApiError(
            422, "validation_error", "Request validation failed.",
            details=[{"field": "new_password", "code": "same_as_current"}],
        )
    revoked = accounts.call(
        auth.conn, "SELECT auth_change_own_password(:old, :new) AS revoked",
        {"old": current_hash, "new": hash_password(body.new_password)},
    )[0]["revoked"]
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True, "revoked_sessions": revoked}
