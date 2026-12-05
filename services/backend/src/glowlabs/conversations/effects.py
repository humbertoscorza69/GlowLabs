"""Store what a finished conversation run decided.

Called by the worker in the same transaction that commits the job result
(``queue.complete``): either the result, the lead, the reply intent, the
handoff and their audit events are all stored, or none of them is. The
transaction carries the tenant context, so every row lands in the job's own
organization and nowhere else.

Every statement is idempotent on its unique key. A second run of the same
event (which the queue already prevents) would change nothing.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from glowlabs.jobs.records import audit

ACTOR = "worker"


def apply(conn: Connection, *, org_id: UUID, job_id: UUID, result: dict[str, Any]) -> None:
    event_id = UUID(result["event"]["id"])
    event = conn.execute(
        text("SELECT id, brand_id, post_id, comment_id, external_event_id, flow_name, author_id"
             " FROM conversation_events WHERE id = :id AND job_id = :job FOR UPDATE"),
        {"id": event_id, "job": job_id},
    ).mappings().first()
    if event is None or any(
        result["event"].get(name) != event[name] for name in ("comment_id", "post_id", "author_id")
    ):
        # The result names an event this job does not own, or describes it
        # differently from what was stored: store nothing.
        raise LookupError("conversation_event_not_found")
    trace = {
        "event_id": str(event_id), "external_event_id": event["external_event_id"],
        "post_id": event["post_id"], "comment_id": event["comment_id"], "simulated": True,
    }

    def record(action: str, entity_type: str, entity_id: UUID, data: dict[str, Any]) -> None:
        audit(conn, org_id=org_id, actor_label=ACTOR, action=action, entity_type=entity_type,
              entity_id=entity_id, job_id=job_id, data={**trace, **data})

    policy, reply = result.get("policy"), result.get("reply")
    lead, handoff = result.get("lead"), result.get("handoff")
    contact_id: UUID | None = None

    if lead is not None:
        row = conn.execute(
            text(
                "INSERT INTO contacts (organization_id, brand_id, platform, platform_user_id,"
                " username, source, synthetic, first_event_id, last_event_id)"
                " VALUES (:org, :brand, :platform, :puid, :username, :source, true, :event, :event)"
                " ON CONFLICT (organization_id, brand_id, platform, platform_user_id) DO UPDATE"
                " SET username = EXCLUDED.username, last_event_id = EXCLUDED.last_event_id,"
                " event_count = contacts.event_count + 1, updated_at = now()"
                " WHERE contacts.last_event_id <> EXCLUDED.last_event_id"
                " RETURNING id, (xmax = 0) AS created"
            ),
            {"org": org_id, "brand": event["brand_id"], "platform": lead["platform"],
             "puid": lead["platform_user_id"], "username": lead["username"],
             "source": lead["source"], "event": event_id},
        ).mappings().first()
        if row is None:  # same event again: the contact is already up to date
            contact_id = conn.execute(
                text("SELECT id FROM contacts WHERE brand_id = :brand AND platform = :platform"
                     " AND platform_user_id = :puid"),
                {"brand": event["brand_id"], "platform": lead["platform"],
                 "puid": lead["platform_user_id"]},
            ).scalar_one()
        else:
            contact_id = row["id"]
            record("conversation.lead_created" if row["created"] else "conversation.lead_updated",
                   "contact", contact_id, {"source": lead["source"]})

    if policy is not None and not policy["allowed"]:
        record("conversation.reply_denied", "conversation_event", event_id,
               {"reason": policy["reason"], "policy_version": policy.get("policy_version")})

    if reply is not None:
        intent_id = conn.execute(
            text(
                "INSERT INTO reply_intents (organization_id, brand_id, event_id, contact_id, job_id,"
                " flow_name, node_id, channel, body, status, transport, transport_ref, policy)"
                " VALUES (:org, :brand, :event, :contact, :job, :flow, :node, :channel, :body,"
                " :status, :transport, :ref, CAST(:policy AS jsonb))"
                " ON CONFLICT (organization_id, event_id, node_id) DO NOTHING RETURNING id"
            ),
            {"org": org_id, "brand": event["brand_id"], "event": event_id, "contact": contact_id,
             "job": job_id, "flow": event["flow_name"], "node": reply["node_id"],
             "channel": reply["channel"], "body": reply["text"], "status": reply["status"],
             "transport": reply["transport"], "ref": reply["transport_ref"],
             "policy": json.dumps(policy)},
        ).scalar()
        if intent_id is not None:
            record("conversation.reply_intended", "reply_intent", intent_id,
                   {"channel": reply["channel"], "transport": reply["transport"],
                    "status": reply["status"], "policy_version": policy.get("policy_version")})

    if handoff is not None and contact_id is not None:
        handoff_id = conn.execute(
            text(
                "INSERT INTO handoffs (organization_id, brand_id, event_id, contact_id, job_id, reason)"
                " VALUES (:org, :brand, :event, :contact, :job, :reason)"
                " ON CONFLICT (organization_id, event_id) DO NOTHING RETURNING id"
            ),
            {"org": org_id, "brand": event["brand_id"], "event": event_id, "contact": contact_id,
             "job": job_id, "reason": handoff["reason"]},
        ).scalar()
        if handoff_id is not None:
            record("conversation.handoff_queued", "handoff", handoff_id, {"reason": handoff["reason"]})

    denial = policy["reason"] if result["outcome"] == "reply_denied" else None
    conn.execute(
        text("UPDATE conversation_events SET outcome = :outcome, denial_reason = :reason,"
             " processed_at = now() WHERE id = :id"),
        {"outcome": result["outcome"], "reason": denial, "id": event_id},
    )
