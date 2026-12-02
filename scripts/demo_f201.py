"""Offline provider slice (F2-01) on the isolated demo stack (scripts\\demo.ps1).

Submits a few ``structured_summary`` jobs through the web address, like a
browser, and prints where to look at each one. Then creates a bookings goal
and requests one synthetic brief for it (``evidence_brief``). The only provider is the
built-in deterministic fake: nothing is called, nothing is paid, and every
output is synthetic. It shows how the platform records each outcome; it says
nothing about any real AI provider.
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
if settings.ai_provider != "fake":
    sys.exit("Refusing to run: the fake provider is not switched on for this stack.")
BASE = f"http://127.0.0.1:{os.environ.get('GLOWLABS_WEB_PORT', '3100')}"
TERMINAL = ("succeeded", "failed", "cancelled", "dead_letter")

# The goal of the synthetic example (docs/examples/synthetic-brief-v1.md).
BOOKINGS_GOAL = {
    "name": "Saturday tasting bookings", "goal_type": "sales", "metric": "custom",
    "metric_label": "Tasting bookings per month", "data_source": "manual", "unit": "count",
    "direction": "increase", "baseline_value": "12", "target_value": "20",
    "starts_on": "2027-01-01", "due_on": "2027-03-31",
}

# (label, input, expected final status, what to look at on the job page)
CASES = [
    ("success, a model was requested",
     {"fake_behavior": "ok", "requested_model": "anything-1"}, "succeeded",
     "Result: synthetic notice, title and points. Usage: requested model 'anything-1', reported"
     " model 'fake-deterministic-1' (they differ, and that is recorded, not corrected)."),
    ("success, the provider reports no usage and no model",
     {"fake_behavior": "ok_usage_unavailable", "fake_report_model": False}, "succeeded",
     "Usage: tokens and cost 'Unknown: the provider did not report it'; no zero is shown."),
    ("rate limited twice, then success",
     {"fake_behavior": "rate_limited", "fake_fail_attempts": 2, "fake_retry_after_seconds": 2}, "succeeded",
     "Timeline: two 'retry scheduled' entries with a delay of at least 2 s; three usage rows."),
    ("output that is not valid",
     {"fake_behavior": "invalid_json"}, "failed",
     "Error: marked as simulated; the badly formed output was discarded. No result is stored."),
    ("the provider needs a new sign-in",
     {"fake_behavior": "auth_required"}, "failed",
     "Failed after one attempt, not retried. The page says the failure is simulated and that"
     " nobody has to sign in. Usage: 'the attempt did not complete'."),
]


def fail(message: str) -> None:
    print(f"FAIL  {message}", flush=True)
    sys.exit(1)


def main() -> None:
    client = httpx.Client(base_url=BASE, headers={"Origin": BASE}, timeout=30)
    login = client.post("/api/v1/auth/login",
                        json={"email": "owner@aurora.test", "password": settings.seed_password})
    if login.status_code != 200:
        fail(f"login answered {login.status_code}")
    me = login.json()
    client.headers["X-CSRF-Token"] = me["csrf_token"]
    org = me["memberships"][0]["organization_id"]
    brands = client.get(f"/api/v1/orgs/{org}/brands").json()["items"]
    brand = next(b for b in brands if b["slug"] == "cafe-lumen")

    for label, job_input, expected, look_at in CASES:
        response = client.post(
            f"/api/v1/orgs/{org}/jobs",
            json={"kind": "structured_summary", "brand_id": brand["id"], "input": job_input},
            headers={"Idempotency-Key": uuid.uuid4().hex},
        )
        if response.status_code != 201:
            fail(f"{label}: submission answered {response.status_code}")
        job = response.json()
        for _ in range(240):
            job = client.get(f"/api/v1/orgs/{org}/jobs/{job['id']}").json()
            if job["status"] in TERMINAL:
                break
            time.sleep(0.5)
        if job["status"] != expected:
            fail(f"{label}: ended '{job['status']}', expected '{expected}'")
        usage = client.get(f"/api/v1/orgs/{org}/jobs/{job['id']}/usage").json()["items"]
        if any(row["provider"] != "fake" for row in usage) or len(usage) != job["attempt"]:
            fail(f"{label}: usage rows do not match the attempts")
        print(f"PASS  {label}: {job['status']} after {job['attempt']} attempt(s)", flush=True)
        print(f"      {BASE}/jobs/{job['id']}", flush=True)
        print(f"      Look at: {look_at}", flush=True)

    brief(client, org, brand)
    print("", flush=True)
    print("Sign in as owner@aurora.test and open the addresses above. All output is synthetic.", flush=True)


def brief(client: httpx.Client, org: str, brand: dict) -> None:
    """A bookings goal and one synthetic brief for it, as the web page would request it."""
    created = client.post(f"/api/v1/orgs/{org}/brands/{brand['id']}/goals", json=BOOKINGS_GOAL)
    if created.status_code != 201:
        fail(f"brief: creating the bookings goal answered {created.status_code}")
    goal = created.json()
    response = client.post(
        f"/api/v1/orgs/{org}/jobs",
        json={"kind": "evidence_brief", "brand_id": brand["id"], "goal_id": goal["id"]},
        headers={"Idempotency-Key": uuid.uuid4().hex},
    )
    if response.status_code != 201:
        fail(f"brief: submission answered {response.status_code}")
    job = response.json()
    for _ in range(120):
        job = client.get(f"/api/v1/orgs/{org}/jobs/{job['id']}").json()
        if job["status"] in TERMINAL:
            break
        time.sleep(0.5)
    if job["status"] != "succeeded":
        fail(f"brief: ended '{job['status']}', expected 'succeeded'")
    result = client.get(f"/api/v1/orgs/{org}/jobs/{job['id']}/result").json()
    document = result["result"]
    primary = document["brief"]["evaluation"]["primary"]
    if result["schema_version"] != "evidence_brief.v1" or document["synthetic"] is not True:
        fail("brief: the result is not a synthetic evidence_brief.v1 document")
    if document["goal"]["id"] != goal["id"] or primary["metric"] != BOOKINGS_GOAL["metric_label"]:
        fail("brief: the result is not measured by the chosen goal")
    print(f"PASS  synthetic brief for the goal '{goal['name']}': succeeded", flush=True)
    print(f"      {BASE}/jobs/{job['id']}", flush=True)
    print("      Look at: the chosen goal, the six invented observations, two hypotheses, then hook,"
          " beats, shots, CTA and how to measure (bookings counted on their own line).", flush=True)
    print(f"      Or request one yourself: {BASE}/brands/{brand['id']} -> Briefs -> Generate synthetic brief.",
          flush=True)


if __name__ == "__main__":
    main()
