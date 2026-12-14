"""Read-only Instagram connection on the isolated demo stack (scripts\\demo.ps1).

Walks the connection through the web address, like a browser, against the
built-in stand-in for Meta: authorize, sync, show unavailable metrics, denied
consent, a reused state, removed access, disconnect. Nothing leaves this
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
TERMINAL = ("succeeded", "failed", "cancelled", "dead_letter")


def fail(message: str) -> None:
    print(f"FAIL  {message}", flush=True)
    sys.exit(1)


class Demo:
    def __init__(self) -> None:
        self.client = httpx.Client(base_url=BASE, headers={"Origin": BASE}, timeout=30,
                                   follow_redirects=False)
        login = self.client.post("/api/v1/auth/login",
                                 json={"email": "owner@aurora.test", "password": settings.seed_password})
        if login.status_code != 200:
            fail(f"login answered {login.status_code}")
        me = login.json()
        self.client.headers["X-CSRF-Token"] = me["csrf_token"]
        org = me["memberships"][0]["organization_id"]
        brands = self.client.get(f"/api/v1/orgs/{org}/brands").json()["items"]
        self.brand = next(b for b in brands if b["slug"] == "cafe-lumen")
        self.org = org
        self.path = f"/api/v1/orgs/{org}/brands/{self.brand['id']}/instagram"

    def status(self) -> dict:
        return self.client.get(self.path).json()

    def authorize(self, answer: dict[str, str]) -> tuple[str, str]:
        """Start an authorization and answer it. Returns (outcome, state)."""
        started = self.client.post(f"{self.path}/connect")
        if started.status_code != 200:
            fail(f"connect answered {started.status_code}")
        url = started.json()["authorization_url"]
        state = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["state"][0]
        dialog = self.client.get(url)
        if dialog.status_code != 200 or "This is not Meta" not in dialog.text:
            fail("the mock authorization page did not identify itself")
        return self.callback({**answer, "state": state}), state

    def callback(self, params: dict[str, str]) -> str:
        back = self.client.get("/api/v1/meta/oauth/callback", params=params)
        if back.status_code != 303:
            fail(f"callback answered {back.status_code}, expected a redirect")
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(back.headers["location"]).query)
        return query.get("instagram", ["?"])[0]

    def sync(self) -> dict:
        submitted = self.client.post(f"{self.path}/sync")
        if submitted.status_code not in (200, 201):
            fail(f"sync answered {submitted.status_code}")
        job_id = submitted.json()["job_id"]
        job: dict = {}
        for _ in range(120):
            job = self.client.get(f"/api/v1/orgs/{self.org}/jobs/{job_id}").json()
            if job["status"] in TERMINAL:
                break
            time.sleep(0.5)
        return job


def main() -> None:
    demo = Demo()
    if demo.status()["mode"] != "mock":
        fail("the stack does not report mock mode")

    # 1. Consent denied: nothing is stored.
    outcome, _ = demo.authorize({"error": "access_denied", "error_reason": "user_denied"})
    if outcome != "denied" or demo.status()["status"] != "not_connected":
        fail(f"denied consent: outcome {outcome}, status {demo.status()['status']}")
    print("PASS  consent denied: reported as denied, nothing connected", flush=True)

    # 2. Consent given: connected, and the token is nowhere in the answer.
    outcome, state = demo.authorize({"code": "mock-code-ok"})
    status = demo.status()
    if outcome != "connected" or status["status"] != "connected":
        fail(f"authorization: outcome {outcome}, status {status['status']}")
    if "token" in " ".join(k for k in status if k not in ("token_expires_at", "token_expiry_known")):
        fail("the status answer carries a token field")
    print(f"PASS  authorized (mock): connected as @{status['username']}, read-only,"
          f" permissions {', '.join(status['scopes'])}", flush=True)

    # 3. The same state again: refused.
    if demo.callback({"code": "mock-code-ok", "state": state}) != "invalid_state":
        fail("a used state was accepted a second time")
    print("PASS  the same state a second time: refused", flush=True)

    # 4. Sync: profile, media, and metrics that are unavailable say so.
    job = demo.sync()
    if job["status"] != "succeeded":
        fail(f"sync ended '{job['status']}'")
    media = demo.client.get(f"{demo.path}/media").json()["items"]
    status = demo.status()
    missing = [(m["ig_media_id"][-1], name, reason) for m in media for name, reason in m["unavailable"].items()]
    if len(media) != 3 or status["profile"]["followers_count"] != 1840 or not missing:
        fail("sync: the profile, the three media or the unavailable metrics are not as expected")
    if any(m["metrics"].get(name) is not None for m in media for name in m["unavailable"]):
        fail("sync: a metric has both a value and a reason")
    print(f"PASS  sync: profile ({status['profile']['followers_count']} followers) and {len(media)} media read;"
          f" {len(missing)} metrics shown as unavailable with a reason, none as zero", flush=True)
    print(f"      {BASE}/jobs/{job['id']}", flush=True)

    # 5. Disconnect: token and data deleted.
    gone = demo.client.post(f"{demo.path}/disconnect")
    left = demo.client.get(f"{demo.path}/media").json()["items"]
    if gone.status_code != 200 or gone.json()["status"] != "disconnected" or left:
        fail("disconnect: the connection or its media is still there")
    print("PASS  disconnect: stored authorization and synced data deleted", flush=True)

    # 6. Access removed at Meta after connecting: the sync fails once and asks to authorize again.
    outcome, _ = demo.authorize({"code": "mock-code-revoked"})
    job = demo.sync()
    status = demo.status()
    if job["status"] != "failed" or (job["error"] or {}).get("code") != "meta_token_invalid":
        fail(f"removed access: the sync ended '{job['status']}' with {job['error']}")
    if status["status"] != "reauthorization_required" or job["attempt"] != 1:
        fail(f"removed access: status {status['status']} after {job['attempt']} attempt(s)")
    print("PASS  access removed at the provider: the sync fails once, is not retried,"
          " and the brand asks to authorize again", flush=True)

    # 7. Left connected for the walk-through in the browser.
    outcome, _ = demo.authorize({"code": "mock-code-ok"})
    if outcome != "connected" or demo.sync()["status"] != "succeeded":
        fail("final authorization and sync did not succeed")
    print("PASS  authorized and synced again; left connected for the browser", flush=True)
    print("", flush=True)
    print(f"All of it used the stand-in for Meta. Brand page: {BASE}/brands/{demo.brand['id']} -> Instagram.",
          flush=True)


if __name__ == "__main__":
    main()
