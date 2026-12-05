"""Dispatch: the policy gate, then the transport. In that order, always.

The workflow asks for a reply; it does not know whether one may be sent or
how. The gate decides from stated facts; only an allowed reply reaches a
transport. Workflow, policy and transport do not import each other: this
module is the only place where they meet.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from glowlabs.conversations.transport import PrivateReply, Transport
from glowlabs.domain.messaging_policy import evaluate_private_reply


def dispatch_private_reply(
    *, transport: Transport, account_ref: str, comment_id: str, text: str,
    eligibility: Any, idempotency_key: str,
) -> dict[str, Any]:
    """``{"policy": decision, "receipt": receipt or None}``."""
    decision = evaluate_private_reply(text=text, eligibility=eligibility)
    if not decision["allowed"]:
        return {"policy": decision, "receipt": None}
    receipt = transport.send_private_reply(PrivateReply(
        account_ref=account_ref, comment_id=comment_id, text=text, idempotency_key=idempotency_key,
    ))
    return {"policy": decision, "receipt": asdict(receipt)}
