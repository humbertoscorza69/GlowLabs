"""Offline conversation workflow on the isolated demo stack (scripts\\demo.ps1).

Posts invented Instagram comments through the web address, like a browser,
waits for each run and prints what was recorded and where to look. Everything
is simulated: no Instagram account is connected, no message is sent, and no
provider of any kind is called.
"""

from __future__ import annotations

import os
import sys
import time
import uuid

import httpx

from glowlabs.config import get_settings

settings = get_settings()
if not settings.db_name.startswith("glowlabs_demo"):
    sys.exit(f"Refusing to run: the selected database is '{settings.db_name}', not the demo database.")
BASE = f"http://127.0.0.1:{os.environ.get('GLOWLABS_WEB_PORT', '3100')}"
RUN = uuid.uuid4().hex[:8]


def fail(message: str) -> None:
    print(f"FAIL  {message}", flush=True)
    sys.exit(1)


def comment(n: int, username: str, text: str, *, messaging_enabled: bool = True, age: float = 1) -> dict:
    return {
        "external_event_id": f"evt-{RUN}-{n}", "post_id": "post-demo-1", "comment_id": f"c-{RUN}-{n}",
        "author_id": f"user-{username}", "author_username": username, "text": text,
        "eligibility": {"messaging_enabled": messaging_enabled, "comment_age_hours": age},
    }


class Demo:
    def __init__(self) -> None:
        self.client = httpx.Client(base_url=BASE, headers={"Origin": BASE}, timeout=30)
        login = self.client.post("/api/v1/auth/login",
                                 json={"email": "owner@aurora.test", "password": settings.seed_password})
        if login.status_code != 200:
            fail(f"login answered {login.status_code}")
        me = login.json()
        self.client.headers["X-CSRF-Token"] = me["csrf_token"]
        self.org = me["memberships"][0]["organization_id"]
        brands = self.client.get(f"/api/v1/orgs/{self.org}/brands").json()["items"]
        self.brand = next(b for b in brands if b["slug"] == "cafe-lumen")

    def send(self, payload: dict, expected_status: int) -> dict:
        response = self.client.post(
            f"/api/v1/orgs/{self.org}/brands/{self.brand['id']}/conversation-events/synthetic", json=payload)
        if response.status_code != expected_status:
            fail(f"event {payload['external_event_id']} answered {response.status_code},"
                 f" expected {expected_status}")
        return response.json()

    def trace(self, event_id: str) -> dict:
        for _ in range(120):
            trace = self.client.get(f"/api/v1/orgs/{self.org}/conversation-events/{event_id}").json()
            if trace["event"]["outcome"] is not None:
                return trace
            if trace["job"] and trace["job"]["status"] in ("failed", "cancelled", "dead_letter"):
                fail(f"the run of event {event_id} ended '{trace['job']['status']}'")
            time.sleep(0.5)
        fail(f"the run of event {event_id} did not finish")
        raise AssertionError

    def counts(self, trace: dict) -> tuple[int, int, int]:
        return len(trace["reply_intents"]), len(trace["contacts"]), len(trace["handoffs"])


def main() -> None:
    demo = Demo()

    # 1. A valid comment: one intended reply, one lead, one handoff.
    first = comment(1, "ana.cliente", "What is the PRICE of the tasting?")
    event = demo.send(first, 201)
    trace = demo.trace(event["id"])
    if trace["event"]["outcome"] != "reply_intended" or demo.counts(trace) != (1, 1, 1):
        fail(f"valid comment: outcome {trace['event']['outcome']}, records {demo.counts(trace)}")
    intent = trace["reply_intents"][0]
    if intent["status"] != "simulated" or intent["transport"] != "fake":
        fail("valid comment: the reply is not marked as simulated")
    actions = {a["action"] for a in trace["audit_events"]}
    for action in ("conversation.event_received", "conversation.reply_intended",
                   "conversation.lead_created", "conversation.handoff_queued"):
        if action not in actions:
            fail(f"valid comment: audit event {action} is missing")
    print("PASS  comment with PRICE: 1 reply recorded (simulated, not sent), 1 lead, 1 handoff", flush=True)
    print(f"      post {trace['event']['post_id']}, comment {trace['event']['comment_id']},"
          f" event {trace['event']['external_event_id']}", flush=True)
    print(f"      {BASE}/conversations/{event['id']}", flush=True)

    # 2. The same event again: nothing new.
    again = demo.send(first, 200)
    trace = demo.trace(event["id"])
    if not again["duplicate"] or again["id"] != event["id"] or demo.counts(trace) != (1, 1, 1):
        fail("repeated event: something was recorded twice")
    print("PASS  the same event again: recognised as a duplicate, still 1 reply, 1 lead, 1 handoff", flush=True)

    # 3. Messaging not allowed: a reason, and no reply.
    denied = demo.send(comment(2, "luis.vecino", "price?", messaging_enabled=False), 201)
    trace = demo.trace(denied["id"])
    if trace["event"]["outcome"] != "reply_denied" or trace["reply_intents"]:
        fail(f"denied comment: outcome {trace['event']['outcome']}, replies {len(trace['reply_intents'])}")
    if trace["event"]["denial_reason"] != "messaging_not_enabled":
        fail(f"denied comment: reason {trace['event']['denial_reason']}")
    print("PASS  comment where messaging is not allowed: no reply recorded,"
          f" reason '{trace['event']['denial_reason']}'; lead and handoff kept for a person", flush=True)
    print(f"      {BASE}/conversations/{denied['id']}", flush=True)

    # 4. No keyword: nothing happens.
    other = demo.send(comment(3, "marta.lectora", "Lovely place!"), 201)
    trace = demo.trace(other["id"])
    if trace["event"]["outcome"] != "no_match" or demo.counts(trace) != (0, 0, 0):
        fail(f"comment without keyword: outcome {trace['event']['outcome']}")
    print("PASS  comment without the keyword: no reply, no lead, no handoff", flush=True)

    # 5. The same person asks again in another comment: the lead is updated, not duplicated.
    second = demo.send(comment(4, "ana.cliente", "And the price for two people?"), 201)
    trace = demo.trace(second["id"])
    contact = trace["contacts"][0] if trace["contacts"] else None
    if contact is None or contact["event_count"] != 2 or len(trace["contacts"]) != 1:
        fail("second comment of the same person: the lead was not updated once")
    print("PASS  second comment by the same person: the same lead, now with 2 events", flush=True)
    print(f"      {BASE}/conversations/{second['id']}", flush=True)

    print("", flush=True)
    print(f"Everything above is simulated. Brand page: {BASE}/brands/{demo.brand['id']} -> Conversations.",
          flush=True)


if __name__ == "__main__":
    main()
