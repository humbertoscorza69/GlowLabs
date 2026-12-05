"""The ``conversation_flow`` job kind: one inbound event through one flow.

Offline slice. Events are synthetic, the transport is the fake one, and no
message is sent. The stored result (``conversation_flow.v1``) is the trace of
the run and the list of what the platform then records: at most one reply
intent, one lead and one handoff per event.
"""

from __future__ import annotations

from typing import Any

from glowlabs.conversations.dispatch import dispatch_private_reply
from glowlabs.conversations.transport import Transport
from glowlabs.domain.conversation_flow import flow_problem, run_flow

KIND = "conversation_flow"
SCHEMA_VERSION = "conversation_flow.v1"
GENERATOR = "glowlabs.conversation_flow"
STAGES = ("match", "dispatch")
CHANNEL = "instagram_private_reply"
LEAD_SOURCE = "instagram_comment"
OUTCOMES = ("no_match", "reply_intended", "reply_denied", "no_reply")
NOTICE = (
    "Simulated run on a synthetic event. No message was sent and no Instagram"
    " account was contacted."
)

# The one flow of this slice. Same shape as a ZernFlow flow (nodes, edges).
PRICE_INQUIRY = {
    "key": "price_inquiry",
    "version": 1,
    "nodes": [
        {"id": "trigger", "type": "trigger", "data": {
            "triggerType": "commentKeyword",
            "keywords": [{"value": "price", "matchType": "contains"}],
        }},
        {"id": "reply", "type": "privateReply", "data": {
            "text": "Hi {{username}}, thanks for asking! We will send you the price list here.",
        }},
        {"id": "lead", "type": "upsertLead", "data": {}},
        {"id": "handoff", "type": "humanTakeover", "data": {"reason": "price_inquiry"}},
    ],
    "edges": [
        {"id": "e1", "source": "trigger", "target": "reply"},
        {"id": "e2", "source": "reply", "target": "lead"},
        {"id": "e3", "source": "lead", "target": "handoff"},
    ],
}
FLOWS = {"price_inquiry.v1": PRICE_INQUIRY}
DEFAULT_FLOW = "price_inquiry.v1"

EVENT_FIELDS = (
    "id", "platform", "kind", "source", "external_event_id", "post_id", "comment_id",
    "author_id", "author_username", "body", "eligibility",
)


def event_snapshot(row: dict[str, Any]) -> dict[str, Any]:
    """The event as it travels in the job input."""
    return {
        name: (row[name] if name == "eligibility" or row[name] is None else str(row[name]))
        for name in EVENT_FIELDS
    }


def event_problem(event: Any) -> str | None:
    if not isinstance(event, dict):
        return "event_malformed"
    for name in EVENT_FIELDS:
        if name == "eligibility":
            continue
        if not isinstance(event.get(name), str) or not event[name]:
            return "event_malformed"
    if event["platform"] != "instagram" or event["kind"] != "comment":
        return "event_kind_unsupported"
    return None


def run_event(*, event: dict[str, Any], flow_name: str, transport: Transport) -> dict[str, Any]:
    """Run the flow and compose the result. Raises ``ValueError`` with a code
    when the input cannot be run at all."""
    flow = FLOWS.get(flow_name)
    problem = event_problem(event) or ("flow_unknown" if flow is None else flow_problem(flow))
    if problem is not None:
        raise ValueError(problem)

    collected: dict[str, Any] = {"policy": None, "reply": None, "lead": None, "handoff": None}

    def on_effect(effect: dict[str, Any]) -> str | None:
        if effect["type"] == "private_reply":
            if collected["policy"] is not None:
                return "skipped"  # one private reply per comment, whatever the flow says
            outcome = dispatch_private_reply(
                transport=transport,
                account_ref="synthetic-account",
                comment_id=event["comment_id"],
                text=effect["text"],
                eligibility=event.get("eligibility"),
                idempotency_key=f"{event['id']}:{effect['node_id']}",
            )
            collected["policy"] = {**outcome["policy"], "node_id": effect["node_id"]}
            receipt = outcome["receipt"]
            if receipt is None:
                return "denied"
            collected["reply"] = {
                "node_id": effect["node_id"], "channel": CHANNEL, "text": effect["text"],
                "status": receipt["status"], "simulated": receipt["simulated"],
                "transport": receipt["transport"], "transport_ref": receipt["reference"],
            }
            return "intended"
        if effect["type"] == "upsert_lead":
            collected["lead"] = {
                "node_id": effect["node_id"], "platform": event["platform"],
                "platform_user_id": event["author_id"], "username": event["author_username"],
                "source": LEAD_SOURCE,
            }
        elif effect["type"] == "handoff":
            collected["handoff"] = {"node_id": effect["node_id"], "reason": effect["reason"]}
        return None

    run = run_flow(
        flow, text=event["body"], post_id=event["post_id"],
        fields={"username": event["author_username"], "platform": event["platform"]},
        on_effect=on_effect,
    )
    if not run["matched"]:
        outcome_name = "no_match"
    elif collected["reply"] is not None:
        outcome_name = "reply_intended"
    elif collected["policy"] is not None:
        outcome_name = "reply_denied"
    else:
        outcome_name = "no_reply"
    return {
        "schema_version": SCHEMA_VERSION,
        "generator": GENERATOR,
        "simulated": True,
        "notice": NOTICE,
        "flow": {"name": flow_name, "key": flow["key"], "version": flow["version"]},
        "event": {k: v for k, v in event.items() if k != "eligibility"},
        "outcome": outcome_name,
        "matched": run["matched"],
        "trigger": run["trigger"],
        "steps": run["steps"],
        "stopped": run["stopped"],
        **collected,
    }


def result_problem(result: Any) -> str | None:
    """The worker's own check of a handler result before anything is stored."""
    if not isinstance(result, dict) or result.get("schema_version") != SCHEMA_VERSION:
        return "unexpected_schema_version"
    if result.get("simulated") is not True or result.get("outcome") not in OUTCOMES:
        return "invalid_result"
    if event_problem({**(result.get("event") or {}), "eligibility": None}) is not None:
        return "invalid_result"
    reply, policy = result.get("reply"), result.get("policy")
    lead, handoff = result.get("lead"), result.get("handoff")
    if result["outcome"] == "no_match" and any(x is not None for x in (reply, policy, lead, handoff)):
        return "invalid_result"
    if reply is not None:
        # A reply without an allowing decision, or one that is not marked
        # simulated, is never stored.
        if not isinstance(policy, dict) or policy.get("allowed") is not True:
            return "invalid_result"
        if not isinstance(reply, dict) or reply.get("simulated") is not True:
            return "invalid_result"
        if reply.get("status") != "simulated" or reply.get("transport") != "fake":
            return "invalid_result"
        if reply.get("channel") != CHANNEL or not isinstance(reply.get("text"), str):
            return "invalid_result"
        if not isinstance(reply.get("node_id"), str) or not isinstance(reply.get("transport_ref"), str):
            return "invalid_result"
    if policy is not None:
        if not isinstance(policy, dict) or not isinstance(policy.get("allowed"), bool):
            return "invalid_result"
        if policy["allowed"] != (policy.get("reason") is None):
            return "invalid_result"
        if not policy["allowed"] and reply is not None:
            return "invalid_result"
    if (result["outcome"] == "reply_intended") != (reply is not None):
        return "invalid_result"
    if (result["outcome"] == "reply_denied") != (policy is not None and reply is None):
        return "invalid_result"
    if lead is not None and (
        not isinstance(lead, dict)
        or lead.get("platform_user_id") != result["event"]["author_id"]
        or lead.get("source") != LEAD_SOURCE
    ):
        return "invalid_result"
    if handoff is not None and (
        not isinstance(handoff, dict) or not isinstance(handoff.get("reason"), str)
        or lead is None
    ):
        return "invalid_result"
    return None
