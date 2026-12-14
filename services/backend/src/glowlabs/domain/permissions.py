"""Role-based permission matrix. Enforced server-side on every operation; the
web client only uses it to hide controls."""

from __future__ import annotations

ROLES = ("owner", "admin", "editor", "reviewer", "viewer")

PERMISSIONS: dict[str, frozenset[str]] = {
    "brand:read": frozenset(ROLES),
    "brand:write": frozenset({"owner", "admin", "editor"}),
    "asset:read": frozenset(ROLES),
    "asset:write": frozenset({"owner", "admin", "editor"}),
    "goal:read": frozenset(ROLES),
    "goal:write": frozenset({"owner", "admin", "editor"}),
    "job:read": frozenset(ROLES),
    "job:submit": frozenset({"owner", "admin", "editor"}),
    "job:cancel": frozenset({"owner", "admin", "editor"}),
    # Inbound events, leads, reply intents and handoffs. Simulating an event
    # creates records, so it needs a writing role.
    "conversation:read": frozenset({"owner", "admin", "editor", "reviewer"}),
    "conversation:simulate": frozenset({"owner", "admin", "editor"}),
    # Instagram connection. Connecting and disconnecting handle a credential;
    # a sync only reads.
    "instagram:read": frozenset(ROLES),
    "instagram:sync": frozenset({"owner", "admin", "editor"}),
    "instagram:connect": frozenset({"owner", "admin"}),
    "audit:read": frozenset({"owner", "admin"}),
    "usage:read": frozenset({"owner", "admin"}),
    "budget:read": frozenset({"owner", "admin"}),
    "budget:write": frozenset({"owner", "admin"}),
    # Members and invitations. Which member an administrator may change, and
    # to which role, is narrower than this: see glowlabs.domain.accounts.
    "member:read": frozenset({"owner", "admin"}),
    "member:manage": frozenset({"owner", "admin"}),
}


def role_can(role: str, permission: str) -> bool:
    return role in PERMISSIONS[permission]


def permissions_for(role: str) -> list[str]:
    return sorted(p for p, roles in PERMISSIONS.items() if role in roles)
