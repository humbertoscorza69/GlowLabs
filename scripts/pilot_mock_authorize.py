"""Authorize the pilot brand against the built-in stand-in for Meta (member
path, over HTTP, as scripts/demo_instagram_link.py does). Only for a pilot stack
started with `scripts\\pilot.ps1 start -Mode mock`: it refuses any other mode.

    python scripts/pilot_mock_authorize.py [--base-url http://127.0.0.1:3300] [--scenario history]

Scenarios are those of glowlabs.integrations.meta.mock (ok, basic, two, history, ...).
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
from pathlib import Path

import httpx

CREDENTIALS = Path(__file__).resolve().parents[1] / ".local" / "pilot" / "credentials.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:3300")
    parser.add_argument("--scenario", default="history")
    args = parser.parse_args()
    if not args.base_url.startswith(("http://127.0.0.1:", "http://localhost:")):
        sys.exit("Refusing: localhost only.")
    creds = json.loads(CREDENTIALS.read_text(encoding="utf-8"))
    client = httpx.Client(base_url=args.base_url, headers={"Origin": args.base_url}, timeout=30)
    login = client.post("/api/v1/auth/login", json={"email": creds["email"], "password": creds["password"]})
    if login.status_code != 200:
        sys.exit(f"sign-in answered {login.status_code}")
    client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
    org = login.json()["memberships"][0]["organization_id"]
    brands = client.get(f"/api/v1/orgs/{org}/brands").json()["items"]
    brand = next(b for b in brands if b["slug"] == creds["brand_slug"])
    path = f"/api/v1/orgs/{org}/brands/{brand['id']}/instagram"
    started = client.post(f"{path}/connect")
    if started.status_code != 200 or started.json()["mode"] != "mock":
        sys.exit(f"Refusing: the stack is not in mock mode (connect answered {started.status_code}).")
    url = started.json()["authorization_url"]
    page = client.get(url)
    if page.status_code != 200 or "This is not Meta" not in page.text:
        sys.exit("the mock authorization page did not identify itself")
    state = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["state"][0]
    back = client.get("/api/v1/meta/oauth/callback",
                      params={"code": f"mock-code-{args.scenario}", "state": state}, follow_redirects=False)
    outcome = urllib.parse.parse_qs(urllib.parse.urlsplit(back.headers.get("location", "")).query).get("instagram", ["?"])[0]
    status = client.get(path).json()
    print(f"callback {back.status_code}, outcome {outcome}; brand status {status['status']} (mode {status['mode']})")
    sys.exit(0 if outcome == "connected" and status["status"] == "connected" else 1)


if __name__ == "__main__":
    main()
