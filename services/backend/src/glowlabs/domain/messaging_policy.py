"""Messaging policy gate: may this private reply be handed to a transport?

Deterministic: the answer depends only on the arguments. No clock, no
database, no network. It is evaluated for every reply before any transport is
called (``glowlabs.conversations.dispatch``); a denial carries a reason and
nothing is handed over.

**These rules are synthetic.** They exist so the gate, its record and its
tests are in place. The limits below are placeholders that were NOT checked
against Meta's current documentation or platform terms, and the facts they
read are stated by whoever builds the synthetic event. Before any live
dispatch the rules, their limits and the source of every fact must be
verified against the official documentation (see docs/conversations.md).
"""

from __future__ import annotations

from typing import Any

POLICY_VERSION = "instagram_private_reply.synthetic.v1"

# Placeholders, to be verified (see the module docstring).
MAX_COMMENT_AGE_HOURS = 168
MAX_REPLY_CHARS = 640

DENIAL_REASONS = (
    "eligibility_missing",
    "self_comment",
    "messaging_not_enabled",
    "comment_too_old",
    "reply_empty",
    "reply_too_long",
)


def eligibility_problem(eligibility: Any) -> str | None:
    """Why the stated facts cannot be used, or None."""
    if not isinstance(eligibility, dict):
        return "eligibility_missing"
    if not isinstance(eligibility.get("messaging_enabled"), bool):
        return "eligibility_missing"
    age = eligibility.get("comment_age_hours")
    if isinstance(age, bool) or not isinstance(age, (int, float)) or age < 0:
        return "eligibility_missing"
    if not isinstance(eligibility.get("commenter_is_account", False), bool):
        return "eligibility_missing"
    return None


def evaluate_private_reply(*, text: str, eligibility: Any) -> dict[str, Any]:
    """``{"allowed", "reason", "policy_version", "facts"}``. The first rule
    that denies decides; ``reason`` is None when allowed."""
    facts = dict(eligibility) if isinstance(eligibility, dict) else {}
    reason: str | None = eligibility_problem(eligibility)
    if reason is None:
        if facts.get("commenter_is_account", False):
            reason = "self_comment"
        elif not facts["messaging_enabled"]:
            reason = "messaging_not_enabled"
        elif facts["comment_age_hours"] > MAX_COMMENT_AGE_HOURS:
            reason = "comment_too_old"
        elif not text.strip():
            reason = "reply_empty"
        elif len(text) > MAX_REPLY_CHARS:
            reason = "reply_too_long"
    return {
        "allowed": reason is None,
        "reason": reason,
        "policy_version": POLICY_VERSION,
        "facts": facts,
        "facts_source": "synthetic_event",
    }
