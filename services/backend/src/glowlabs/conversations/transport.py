"""Outbound transport boundary.

A transport takes one reply that the policy gate already allowed and tries to
deliver it. This is the only place where a message could ever leave GlowLabs,
and the only thing the future direct Meta adapter replaces (see
docs/conversations.md). The single implementation here delivers nothing.

Shape guided by OpenReply (https://github.com/diwennee/openreply, commit
553bd17c48b1b58d145ad4091377ae1c38e4f320, ``lib/meta/client.ts``
``sendPrivateReply``: one account, one comment id as recipient, one text).
Reference only; no code was copied.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PrivateReply:
    """What a transport needs and nothing else. No tenant identifiers, no
    contact record, no flow state."""

    account_ref: str  # the brand's connected account; synthetic in this slice
    comment_id: str  # the recipient is "whoever wrote this comment"
    text: str
    idempotency_key: str  # same reply, same key: a transport must not send twice


@dataclass(frozen=True)
class Receipt:
    transport: str
    status: str  # "simulated" is the only status that exists in this slice
    simulated: bool
    reference: str


class Transport(Protocol):
    name: str

    def send_private_reply(self, reply: PrivateReply) -> Receipt: ...


class FakeTransport:
    """Sends nothing: no network, no file, no process. The receipt says so."""

    name = "fake"

    def send_private_reply(self, reply: PrivateReply) -> Receipt:
        digest = hashlib.sha256(reply.idempotency_key.encode("utf-8")).hexdigest()[:16]
        return Receipt(transport=self.name, status="simulated", simulated=True,
                       reference=f"simulated-{digest}")


def get_transport(name: str | None) -> Transport:
    """Only the fake exists. Anything else is a configuration error, never a
    silent fallback to a transport that might deliver."""
    if name in (None, "fake"):
        return FakeTransport()
    raise ValueError(f"unknown transport: {name}")
