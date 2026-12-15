"""Client connection link and history import on the isolated demo stack
(scripts\\demo.ps1).

Two separate HTTP clients stand for two browsers: the agency operator, signed
in, and the client, who has no GlowLabs account and holds only the link. All
of it runs against the built-in stand-in for Meta. Nothing leaves this
machine, no real account is involved and every number is invented.
"""

from __future__ import annotations

import os
import sys
import time
import urllib.parse

import httpx

from glowlabs.config import get_settings

settings = get_settings()
if not settings.db_name.startswith("glowlabs_demo"):
    sys.exit(f"Refusing to run: the selected database is '{settings.db_name}', not the demo database.")
if settings.meta_mode != "mock":
    sys.exit("Refusing to run: the Meta stand-in is not switched on for this stack.")
BASE = f"http://127.0.0.1:{os.environ.get('GLOWLABS_WEB_PORT', '3100')}"
ACTIVE = ("queued", "running", "waiting")


def fail(message: str) -> None:
    print(f"FAIL  {message}", flush=True)
    sys.exit(1)


def ok(message: str) -> None:
    print(f"PASS  {message}", flush=True)


def browser() -> httpx.Client:
    """A browser with its own cookies and no session."""
    return httpx.Client(base_url=BASE, headers={"Origin": BASE}, timeout=30, follow_redirects=False)


def signed_in(email: str) -> tuple[httpx.Client, dict]:
    client = browser()
    login = client.post("/api/v1/auth/login", json={"email": email, "password": settings.seed_password})
    if login.status_code != 200:
        fail(f"login of {email} answered {login.status_code}")
    client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
    return client, login.json()


def start(client: httpx.Client, token: str) -> str:
    """The client presses Continue. Returns the state of the new authorization."""
    started = client.post("/api/v1/meta/client-link/start", json={"token": token})
    if started.status_code != 200:
        fail(f"start from the link answered {started.status_code}: {started.text[:200]}")
    url = started.json()["authorization_url"]
    page = client.get(url)
    if page.status_code != 200 or "This is not Meta" not in page.text:
        fail("the mock authorization page did not identify itself")
    return urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["state"][0]


def callback(client: httpx.Client, params: dict[str, str]) -> str:
    back = client.get("/api/v1/meta/oauth/callback", params=params)
    if back.status_code != 303:
        fail(f"callback answered {back.status_code}, expected a redirect")
    target = urllib.parse.urlsplit(back.headers["location"])
    if target.path != "/connect/result":
        fail(f"the client was sent to {target.path}, not to its own result page")
    return urllib.parse.parse_qs(target.query).get("outcome", ["?"])[0]


def main() -> None:
    agency, me = signed_in("owner@aurora.test")
    org = me["memberships"][0]["organization_id"]
    brands = agency.get(f"/api/v1/orgs/{org}/brands").json()["items"]
    brand = next(b for b in brands if b["slug"] == "cafe-lumen")
    path = f"/api/v1/orgs/{org}/brands/{brand['id']}/instagram"

    def new_link() -> tuple[str, str]:
        made = agency.post(f"{path}/invitations", json={"expires_in_hours": 24})
        if made.status_code != 201:
            fail(f"generating a link answered {made.status_code}: {made.text[:200]}")
        url = urllib.parse.urlsplit(made.json()["url"])
        if url.path != "/connect" or url.query or len(url.fragment) < 20:
            fail("the link does not carry its secret in the address fragment only")
        return made.json()["id"], url.fragment

    def link(link_id: str) -> dict:
        return next(i for i in agency.get(f"{path}/invitations").json()["items"] if i["id"] == link_id)

    def history() -> dict:
        return agency.get(f"{path}/history").json()

    def wait_import() -> dict:
        for _ in range(240):
            view = history()
            if view["import"] and view["import"]["status"] not in ACTIVE:
                return view
            time.sleep(0.5)
        fail("the import did not settle in two minutes")
        return {}

    # 1. The operator generates a link; the client opens it in another browser.
    link_id, token = new_link()
    client = browser()
    seen = client.post("/api/v1/meta/client-link/inspect", json={"token": token}).json()
    if seen.get("status") != "pending" or seen.get("brand_name") != brand["name"] or not seen.get("read_only"):
        fail(f"the client's page shows {seen}")
    if client.get("/api/v1/auth/me").status_code != 401:
        fail("the client browser has a session")
    ok(f"link generated; a browser with no session sees '{seen['brand_name']}' of"
       f" '{seen['organization_name']}', read-only")

    # 2. The client says no. The link stays usable.
    state = start(client, token)
    outcome = callback(client, {"error": "access_denied", "error_reason": "user_denied", "state": state})
    if outcome != "denied" or link(link_id)["status"] != "pending" or link(link_id)["last_outcome"] != "denied":
        fail(f"denial: outcome {outcome}, link {link(link_id)}")
    ok("client denies: reported to both sides, nothing connected, link still pending")

    # 3. The client tries again and allows. A fresh state every time. The
    #    brand is already connected to another account (the demo before this
    #    one), so nothing changes until the agency approves.
    before = agency.get(path).json()
    state = start(client, token)
    outcome = callback(client, {"code": "mock-code-history", "state": state})
    shown = client.get("/api/v1/meta/client-link/result").json()
    status = agency.get(path).json()
    pending = status.get("pending_replacement")
    if before["status"] == "connected":
        if outcome != "awaiting_approval" or shown.get("outcome") != "awaiting_approval" or not pending:
            fail(f"replacement: outcome {outcome}, client page {shown}, pending {pending}")
        if status["username"] != before["username"] or link(link_id)["status"] != "used":
            fail(f"replacement: the connection changed before approval ({status['username']})")
        viewer, _ = signed_in("owner@boreal.test")
        if viewer.post(f"{path}/pending-replacement/{pending['id']}/approve").status_code not in (403, 404):
            fail("another organization could approve the replacement")
        approved = agency.post(f"{path}/pending-replacement/{pending['id']}/approve")
        if approved.status_code != 200:
            fail(f"approving answered {approved.status_code}: {approved.text[:200]}")
        ok(f"client allows another account: client page says waiting for the agency; @{before['username']}"
           f" stays connected until a member approves (would delete {pending['media_to_delete']} stored"
           f" media); another organization cannot approve; approved")
        outcome = "connected"
        shown = client.get("/api/v1/meta/client-link/result").json()
        status = agency.get(path).json()
    if outcome != "connected" or shown.get("outcome") != "connected" or not shown.get("username"):
        fail(f"authorization: outcome {outcome}, client page {shown}")
    if status["status"] != "connected" or status["username"] != shown["username"] or link(link_id)["status"] != "used":
        fail(f"authorization: agency sees {status['status']}, link {link(link_id)['status']}")
    ok(f"client allows: client page shows @{shown['username']} connected to {shown['brand_name']};"
       f" agency page shows connected, link used")

    # 4. Replay and reuse.
    if callback(client, {"code": "mock-code-history", "state": state}) != "invalid_state":
        fail("a used state was accepted a second time")
    again = client.post("/api/v1/meta/client-link/start", json={"token": token})
    if again.status_code != 409 or again.json()["error"]["code"] != "invitation_used":
        fail(f"a used link started again: {again.status_code}")
    ok("the same state a second time: refused; the used link cannot start again")

    # 5. Another browser, a revoked link, another tenant.
    second_id, second = new_link()
    state = start(client, second)
    if callback(browser(), {"code": "mock-code-ok", "state": state}) != "invalid_state":
        fail("a callback from a browser that did not start the authorization was accepted")
    revoked = agency.post(f"{path}/invitations/{second_id}/revoke")
    refused = client.post("/api/v1/meta/client-link/start", json={"token": second})
    if revoked.status_code != 200 or refused.status_code != 409 or refused.json()["error"]["code"] != "invitation_revoked":
        fail(f"revocation: revoke {revoked.status_code}, start {refused.status_code}")
    other, _ = signed_in("owner@boreal.test")
    if other.get(f"{path}/invitations").status_code != 404 or other.get(f"{path}/history").status_code != 404:
        fail("another organization can see this brand's links or import")
    if agency.get(path).json()["username"] != shown["username"]:
        fail("the connection changed")
    ok("a callback from another browser: refused; revoked link: refused; another organization: sees nothing")

    # 6. History import, paused by a limit, beyond the quick sync's 25.
    first = agency.post(f"{path}/history", json={"max_items": 50})
    if first.status_code != 201:
        fail(f"starting the import answered {first.status_code}: {first.text[:200]}")
    view = wait_import()
    imported, coverage = view["import"], view["coverage"]
    if imported["status"] != "paused" or imported["pause_reason"] != "item_limit" or coverage["stored_total"] != 50:
        fail(f"limited import: {imported['status']}/{imported['pause_reason']}, stored {coverage['stored_total']}")
    if "not_exhausted" not in [g["code"] for g in coverage["gaps"]]:
        fail("a paused import does not say that older media was not read")
    ok(f"import history with a limit of 50: paused at {coverage['stored_total']} media"
       f" ({imported['pages_done']} pages), oldest {coverage['oldest_posted_at'][:10]}, marked incomplete")

    # 7. Resume from the checkpoint until the provider has no more.
    if agency.post(f"{path}/history", json={}).status_code != 201:
        fail("resuming the import was refused")
    view = wait_import()
    imported, coverage = view["import"], view["coverage"]
    gaps = {g["code"]: g["count"] for g in coverage["gaps"]}
    if imported["status"] != "completed" or not imported["exhausted"] or coverage["stored_total"] != 137:
        fail(f"resumed import: {imported['status']}, stored {coverage['stored_total']}")
    if imported["runs"] != 2 or gaps.get("provider_count_mismatch") != 3 or not coverage["unavailable"]:
        fail(f"resumed import: runs {imported['runs']}, gaps {gaps}")
    ok(f"resumed: completed, {coverage['stored_total']} media stored once"
       f" (provider says {coverage['provider_media_count']}: gap of {gaps['provider_count_mismatch']} shown),"
       f" oldest {coverage['oldest_posted_at'][:10]}")
    reasons = sorted({(u["reason"]) for u in coverage["unavailable"]})
    print(f"      unavailable metrics by reason: {', '.join(reasons)};"
          f" other gaps: {', '.join(sorted(c for c in gaps if c != 'provider_count_mismatch')) or 'none'}", flush=True)

    # 8. The quick sync keeps the history.
    job_id = agency.post(f"{path}/sync").json()["job_id"]
    for _ in range(120):
        if agency.get(f"/api/v1/orgs/{org}/jobs/{job_id}").json()["status"] in ("succeeded", "failed",
                                                                               "cancelled", "dead_letter"):
            break
        time.sleep(0.5)
    page = agency.get(f"{path}/media", params={"limit": 25, "offset": 125}).json()
    if page["total"] != 137 or len(page["items"]) != 12:
        fail(f"after a quick sync: total {page['total']}, last page {len(page['items'])}")
    ok("quick sync afterwards: the 137 imported media are still there, none duplicated")
    print("", flush=True)
    print(f"All of it used the stand-in for Meta. Brand page: {BASE}/brands/{brand['id']} -> Instagram.",
          flush=True)


if __name__ == "__main__":
    main()
