"""Helpers for the account-administration tests (members, invitations,
password change). Everything is synthetic: ``.test`` addresses only."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Engine, text

from conftest import TEST_PASSWORD, ApiClient
from glowlabs.security import hash_password

NEW_PASSWORD = "a-new-synthetic-password"


def add_user(owner_engine: Engine, email: str, org_id=None, role: str | None = None,
             status: str = "active", password: str = TEST_PASSWORD) -> Any:
    """Create a fixture user as the schema owner, optionally with a membership."""
    with owner_engine.begin() as conn:
        user_id = conn.execute(
            text("INSERT INTO users (email, display_name, password_hash)"
                 " VALUES (:e, :n, :h) RETURNING id"),
            {"e": email, "n": email.split("@")[0].title(), "h": hash_password(password)},
        ).scalar_one()
        if org_id is not None:
            conn.execute(
                text("INSERT INTO memberships (organization_id, user_id, role, status)"
                     " VALUES (:o, :u, :r, :s)"),
                {"o": org_id, "u": user_id, "r": role, "s": status},
            )
    return user_id


def members_url(org_id, user_id=None) -> str:
    base = f"/api/v1/orgs/{org_id}/members"
    return f"{base}/{user_id}" if user_id else base


def invitations_url(org_id) -> str:
    return f"/api/v1/orgs/{org_id}/invitations"


def invite(client: ApiClient, org_id, email: str, role: str = "editor"):
    return client.post(invitations_url(org_id), json={"email": email, "role": role})


def membership(owner_engine: Engine, org_id, user_id) -> tuple[str, str] | None:
    with owner_engine.connect() as conn:
        row = conn.execute(
            text("SELECT role, status FROM memberships WHERE organization_id = :o AND user_id = :u"),
            {"o": org_id, "u": user_id},
        ).first()
    return tuple(row) if row else None


def audit_actions(owner_engine: Engine, org_id, prefix: str) -> list[str]:
    with owner_engine.connect() as conn:
        return list(conn.execute(
            text("SELECT action FROM audit_events WHERE organization_id = :o AND action LIKE :p"
                 " ORDER BY created_at, id"),
            {"o": org_id, "p": prefix + "%"},
        ).scalars())


def error_code(response) -> str:
    return response.json()["error"]["code"]
