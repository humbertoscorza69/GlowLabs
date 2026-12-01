"""VS-01 demo walk-through against the isolated demo stack (scripts\\demo.ps1).

Talks to the web address only, like a browser: every request goes through the
same-origin proxy to the API. Synthetic fixture users and data; nothing
leaves the machine. Prints one line per step and exits non-zero on the first
step that does not behave as documented in docs/demo-vs01.md.
"""

from __future__ import annotations

import hashlib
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
PNG = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]) + b"glowlabs-demo" * 400
STEP = 0


def ok(message: str) -> None:
    global STEP
    STEP += 1
    print(f"PASS {STEP:02d}  {message}", flush=True)


def expect(condition: bool, message: str) -> None:
    if not condition:
        print(f"FAIL {STEP + 1:02d}  {message}", flush=True)
        sys.exit(1)


def browser(email: str | None = None, password: str | None = None) -> tuple[httpx.Client, dict]:
    client = httpx.Client(base_url=BASE, headers={"Origin": BASE}, timeout=30)
    me: dict = {}
    if email:
        response = client.post("/api/v1/auth/login",
                               json={"email": email, "password": password or settings.seed_password})
        expect(response.status_code == 200, f"login of {email} answered {response.status_code}")
        me = response.json()
        client.headers["X-CSRF-Token"] = me["csrf_token"]
    return client, me


def run_snapshot(client: httpx.Client, org: str, brand: str) -> tuple[dict, dict]:
    job = client.post(f"/api/v1/orgs/{org}/jobs", json={"kind": "brand_snapshot", "brand_id": brand},
                      headers={"Idempotency-Key": uuid.uuid4().hex}).json()
    for _ in range(120):
        current = client.get(f"/api/v1/orgs/{org}/jobs/{job['id']}").json()
        if current["status"] in ("succeeded", "failed", "cancelled", "dead_letter"):
            break
        time.sleep(0.5)
    expect(current["status"] == "succeeded", f"snapshot job ended as {current['status']}")
    return current, client.get(f"/api/v1/orgs/{org}/jobs/{job['id']}/result").json()


def main() -> None:
    anonymous, _ = browser()
    expect(anonymous.get("/login").status_code == 200, "login page not served")
    expect(anonymous.get("/api/v1/auth/me").status_code == 401, "an anonymous visitor got a session")
    ok("web is up; an anonymous visitor has no session")

    alice, me = browser("owner@aurora.test")
    expect([m["organization_name"] for m in me["memberships"]] == ["Aurora Studio"], "unexpected organizations")
    org = me["memberships"][0]["organization_id"]
    ok("owner@aurora.test signs in and has one organization: Aurora Studio (role owner)")

    brands = alice.get(f"/api/v1/orgs/{org}/brands").json()["items"]
    expect(sorted(b["name"] for b in brands) == ["Café Lumen", "Nido Yoga"], "unexpected brands")
    brand = next(b["id"] for b in brands if b["slug"] == "cafe-lumen")
    ok("the organization shows its two brands and nothing of the other tenant")

    goal = alice.post(f"/api/v1/orgs/{org}/brands/{brand}/goals", json={
        "name": "Newsletter sign-ups (demo)", "goal_type": "leads", "metric": "leads",
        "data_source": "web_analytics", "unit": "count", "direction": "increase",
        "baseline_value": "120", "target_value": "200", "starts_on": "2027-01-01", "due_on": "2027-03-31"})
    expect(goal.status_code == 201, f"goal creation answered {goal.status_code}")
    bad = alice.post(f"/api/v1/orgs/{org}/brands/{brand}/goals", json={
        "name": "Sales from likes", "goal_type": "sales", "metric": "revenue", "data_source": "instagram_insights",
        "unit": "currency", "currency": "EUR", "direction": "increase", "baseline_null_reason": "not_measured_yet",
        "target_value": "1000", "starts_on": "2027-01-01", "due_on": "2027-03-31"})
    expect(bad.status_code == 422, "a revenue goal measured with Instagram insights was accepted")
    ok("the brand cafe-lumen gets a measurable goal; a sales goal measured by engagement data is refused")

    first_job, first = run_snapshot(alice, org, brand)
    _, second = run_snapshot(alice, org, brand)
    expect(first["schema_version"] == "brand_snapshot.v1", "unexpected result schema")
    expect(first["result"]["profile_hash"] == second["result"]["profile_hash"], "snapshot is not deterministic")
    ok(f"two snapshot jobs of the same brand succeed with the same profile hash {first['result']['profile_hash'][:12]}...")

    events = [e["action"] for e in alice.get(f"/api/v1/orgs/{org}/jobs/{first_job['id']}/events").json()["items"]]
    expect(events[0] == "job.submitted" or "job.submitted" in events, f"audit trail is {events}")
    usage = alice.get(f"/api/v1/orgs/{org}/jobs/{first_job['id']}/usage").json()["items"]
    expect(len(usage) == 1, "expected one usage record for the attempt")
    record = usage[0]
    expect(record["duration_ms"] is not None, "duration was not measured")
    expect(record["input_tokens"] is None and record["tokens_null_reason"], "unknown tokens must be null with a reason")
    expect(record["cost_amount"] is None and record["cost_null_reason"], "unknown cost must be null with a reason")
    ok(f"result, audit trail ({len(events)} events) and one usage record: duration measured,"
       f" tokens and cost null with reasons ({record['tokens_null_reason']}, {record['cost_null_reason']})")

    upload = alice.post(f"/api/v1/orgs/{org}/brands/{brand}/assets", content=PNG,
                        headers={"content-type": "image/png", "x-filename": "demo-logo.png"})
    expect(upload.status_code == 201, f"upload answered {upload.status_code}")
    asset = upload.json()
    content = alice.get(f"/api/v1/orgs/{org}/assets/{asset['id']}/content").content
    digest = hashlib.sha256(PNG).hexdigest()
    expect(hashlib.sha256(content).hexdigest() == digest == asset["sha256"], "downloaded bytes differ from the upload")
    disguised = alice.post(f"/api/v1/orgs/{org}/brands/{brand}/assets", content=b"MZ" + bytes(300),
                           headers={"content-type": "image/png", "x-filename": "fake.png"})
    expect(disguised.status_code == 415, f"a disguised executable answered {disguised.status_code}")
    ok(f"a file is uploaded and downloaded with the same SHA-256 {digest[:12]}...; a disguised executable is refused")

    bob, me_b = browser("owner@boreal.test")
    org_b = me_b["memberships"][0]["organization_id"]
    probes = {
        "brands": bob.get(f"/api/v1/orgs/{org}/brands"),
        "brand": bob.get(f"/api/v1/orgs/{org_b}/brands/{brand}"),
        "job": bob.get(f"/api/v1/orgs/{org_b}/jobs/{first_job['id']}"),
        "result": bob.get(f"/api/v1/orgs/{org}/jobs/{first_job['id']}/result"),
        "file": bob.get(f"/api/v1/orgs/{org_b}/assets/{asset['id']}/content"),
        "file via A": bob.get(f"/api/v1/orgs/{org}/assets/{asset['id']}/content"),
        "members": bob.get(f"/api/v1/orgs/{org}/members"),
        "goals": bob.get(f"/api/v1/orgs/{org_b}/brands/{brand}/goals"),
    }
    leaked = {name: r.status_code for name, r in probes.items() if r.status_code != 404}
    expect(not leaked, f"second tenant reached data of the first: {leaked}")
    expect([b["name"] for b in bob.get(f"/api/v1/orgs/{org_b}/brands").json()["items"]] == ["Fjord Outdoor"],
           "second tenant does not see exactly its own brand")
    ok("owner@boreal.test (second tenant) gets 404 for the first tenant's brands, job, result, file, goals and members")

    viewer, _ = browser("viewer@aurora.test")
    expect(viewer.get(f"/api/v1/orgs/{org}/brands").status_code == 200, "viewer cannot read brands")
    expect(viewer.post(f"/api/v1/orgs/{org}/brands", json={"name": "X", "slug": "x"}).status_code == 403,
           "viewer could create a brand")
    expect(viewer.get(f"/api/v1/orgs/{org}/members").status_code == 403, "viewer could list members")
    ok("viewer@aurora.test can read but not change, and cannot see members")

    # Account journeys touched by the latest corrections, on accounts created here.
    email = f"demo-{uuid.uuid4().hex[:8]}@aurora.test"
    invitation = alice.post(f"/api/v1/orgs/{org}/invitations", json={"email": email, "role": "editor"})
    expect(invitation.status_code == 201, f"invitation answered {invitation.status_code}")
    token = invitation.json()["token"]
    registered = anonymous.post("/api/v1/invitations/register",
                                json={"token": token, "display_name": "Demo Person", "password": "demo-first-password"})
    expect(registered.status_code == 201, f"registration answered {registered.status_code}")
    expect(anonymous.post("/api/v1/invitations/lookup", json={"token": token}).status_code == 410,
           "the invitation could be used twice")
    member, me_m = browser(email, "demo-first-password")
    expect([m["role"] for m in me_m["memberships"]] == ["editor"], "invited role not applied")
    ok("an invited person creates an account with a password of their own; the link works once")

    second_session, _ = browser(email, "demo-first-password")
    changed = member.post("/api/v1/auth/password",
                          json={"current_password": "demo-first-password", "new_password": "demo-second-password"})
    expect(changed.status_code == 200 and changed.json()["revoked_sessions"] == 2, "password change did not end both sessions")
    expect(member.get("/api/v1/auth/me").status_code == 401 and second_session.get("/api/v1/auth/me").status_code == 401,
           "a session survived the password change")
    old = anonymous.post("/api/v1/auth/login", json={"email": email, "password": "demo-first-password"})
    expect(old.status_code == 401, "the old password still signs in")
    member, _ = browser(email, "demo-second-password")
    ok("changing the password ends every session of that user; only the new password signs in")

    members = alice.get(f"/api/v1/orgs/{org}/members").json()["items"]
    member_id = next(m["user_id"] for m in members if m["email"] == email)
    expect(alice.patch(f"/api/v1/orgs/{org}/members/{member_id}", json={"status": "revoked"}).status_code == 200,
           "revocation failed")
    expect(member.get(f"/api/v1/orgs/{org}/brands").status_code == 404, "a revoked member still has access")
    ok("revoking the membership closes the organization for the member's open session at once")

    high = alice.post(f"/api/v1/orgs/{org}/invitations", json={"email": f"boss-{uuid.uuid4().hex[:6]}@aurora.test", "role": "admin"})
    admin_token = high.json()["token"]
    expect(anonymous.post("/api/v1/invitations/register", json={
        "token": admin_token, "display_name": "Demo Admin", "password": "demo-admin-password"}).status_code == 201,
        "administrator registration failed")
    admin, _ = browser(high.json()["email"], "demo-admin-password")
    owner_invite = alice.post(f"/api/v1/orgs/{org}/invitations", json={"email": "future-owner@aurora.test", "role": "owner"})
    expect(owner_invite.status_code == 201, "owner invitation failed")
    replaced = admin.post(f"/api/v1/orgs/{org}/invitations", json={"email": "future-owner@aurora.test", "role": "viewer"})
    expect(replaced.status_code == 403, f"an administrator replaced an owner invitation ({replaced.status_code})")
    expect(anonymous.post("/api/v1/invitations/lookup", json={"token": owner_invite.json()["token"]}).status_code == 200,
           "the owner invitation was damaged by the refused replacement")
    ok("an administrator cannot replace an invitation for an owner; the original link still works")

    print(f"\nDEMO PASSED: {STEP} steps. Database '{settings.db_name}', web {BASE}.")


if __name__ == "__main__":
    main()
