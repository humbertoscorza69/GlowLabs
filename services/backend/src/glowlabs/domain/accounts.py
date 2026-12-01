"""Account administration rules shared by the API: who may assign which role
and the translation of the database's refusals.

The database enforces the same rules (migration 0010): the functions there
re-check the actor under a lock, so this module is what the API uses to give
good answers and to tell the web client what it may offer, not the last line
of defence. ``tests/backend/test_members.py`` checks that both agree.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from glowlabs.api.errors import ApiError
from glowlabs.domain.permissions import ROLES

LIMITED_ROLES = ("editor", "reviewer", "viewer")


def may_assign(actor_role: str, current_role: str | None, new_role: str) -> bool:
    """An owner may do anything. An administrator manages only editors,
    reviewers and viewers and may only assign those roles."""
    if actor_role == "owner":
        return True
    return (
        actor_role == "admin"
        and (current_role or "viewer") in LIMITED_ROLES
        and new_role in LIMITED_ROLES
    )


def assignable_roles(actor_role: str, current_role: str | None) -> list[str]:
    return [role for role in ROLES if may_assign(actor_role, current_role, role)]


# identifier raised by the database -> (HTTP status, API error code, message)
_REFUSALS: dict[str, tuple[int, str, str]] = {
    "forbidden": (403, "forbidden", "Your role does not allow this action."),
    "member_not_found": (404, "member_not_found", "Member not found."),
    "member_change_not_allowed": (
        403, "member_change_not_allowed", "Your role does not allow this change to this member."),
    "last_owner": (409, "last_owner", "An organization must keep at least one active owner."),
    "invalid_value": (422, "validation_error", "Request validation failed."),
    "invitation_role_not_allowed": (
        403, "invitation_role_not_allowed", "Your role does not allow inviting with this role."),
    "already_member": (409, "already_member", "This person is already a member."),
    "invitation_not_found": (404, "invitation_not_found", "Invitation not found."),
    "invitation_not_pending": (409, "invitation_not_pending", "The invitation is no longer open."),
    "invitation_invalid": (404, "invitation_invalid", "This invitation link is not valid."),
    "invitation_used": (410, "invitation_used", "This invitation was already used."),
    "invitation_revoked": (410, "invitation_revoked", "This invitation was withdrawn."),
    "invitation_expired": (410, "invitation_expired", "This invitation has expired."),
    "invitation_email_mismatch": (
        403, "invitation_email_mismatch", "This invitation is for a different account."),
    "account_exists": (409, "account_exists", "An account with this e-mail exists. Sign in to accept."),
    # Login: the password (or the account) changed between verification and
    # session issuance. Indistinguishable from a wrong password, on purpose.
    "credentials_changed": (401, "invalid_credentials", "Invalid e-mail or password."),
    "password_changed_concurrently": (
        409, "password_changed_concurrently", "The password was changed in the meantime."),
}
ACCOUNT_SQLSTATE = "GL001"


def refusal(identifier: str) -> ApiError:
    status, code, message = _REFUSALS[identifier]
    return ApiError(status, code, message)


def call(conn: Connection, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Run one account function inside a savepoint; a refusal by the database
    becomes the matching ``ApiError`` and leaves the request transaction usable."""
    try:
        with conn.begin_nested():
            return [dict(row) for row in conn.execute(text(sql), params).mappings().all()]
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == ACCOUNT_SQLSTATE:
            identifier = (exc.orig.diag.message_primary or "").strip()
            if identifier in _REFUSALS:
                raise refusal(identifier) from None
        raise
