"""First smoke test of a live (or mock) Instagram pilot, through the HTTP API.

Run it AFTER the account was authorized in the browser (or, for the mock stack,
after scripts/pilot_mock_authorize.py). It signs in as the seeded pilot member
(password from .local/pilot/credentials.json, never printed), and for one brand:

  login, connection (status, profile, permissions), quick sync (recent 25),
  recent Reels with their metrics, history import until it settles, report.

It never handles Meta credentials or tokens and never reads the token column:
it only calls the GlowLabs API, whose answers carry no token. The report goes to
.local/pilot/smoke-<UTC>.json and .md. Exit code: 0 all steps PASS, 1 a step
FAILed, 2 the test could not start (no credentials, stack not reachable).

    python scripts/pilot_smoke.py [--base-url http://127.0.0.1:3300] [--brand pilot-brand]
        [--max-items 50] [--timeout 900] [--redact] [--skip-history]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pilot_smoke_report as rep  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PILOT_DIR = ROOT / ".local" / "pilot"
ACTIVE = ("queued", "running", "waiting")
JOB_DONE = ("succeeded", "failed", "cancelled", "dead_letter")
RECENT = 25


class StepFailed(Exception):
    pass


class Smoke:
    def __init__(self, args: argparse.Namespace, creds: dict[str, str]) -> None:
        self.args, self.creds = args, creds
        self.redact = rep.Redactor(args.redact)
        self.client = httpx.Client(base_url=args.base_url, headers={"Origin": args.base_url}, timeout=30)
        self.run: dict[str, Any] = {"steps": [], "warnings": [], "brand_slug": args.brand}
        self.path = ""
        self.org = ""
        self.failed = False

    # -- plumbing ---------------------------------------------------------
    def step(self, name: str, fn: Callable[[], str]) -> None:
        started = time.monotonic()
        try:
            detail, status = fn(), "PASS"
        except StepFailed as exc:
            detail, status = str(exc), "FAIL"
        except httpx.HTTPError as exc:
            detail, status = f"request failed ({type(exc).__name__})", "FAIL"
        except (KeyError, IndexError, TypeError, ValueError):
            detail, status = "an answer did not have the expected shape", "FAIL"
        self.failed |= status == "FAIL"
        detail = rep.scrub_text(detail) or ""
        self.run["steps"].append({"name": name, "status": status, "duration_s": round(time.monotonic() - started, 1),
                                  "detail": detail})
        print(f"{status}  {name}: {detail}", flush=True)

    def skip(self, name: str, why: str) -> None:
        self.run["steps"].append({"name": name, "status": "SKIP", "duration_s": 0.0, "detail": why})
        print(f"SKIP  {name}: {why}", flush=True)

    def get(self, url: str, **kw: Any) -> Any:
        answer = self.client.get(url, **kw)
        if answer.status_code != 200:
            raise StepFailed(f"GET {url.rsplit('/', 1)[-1] or url} answered {answer.status_code}")
        return answer.json()

    def wait_job(self, job_id: str, timeout: float) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = self.get(f"/api/v1/orgs/{self.org}/jobs/{job_id}")
            if job["status"] in JOB_DONE:
                return job
            time.sleep(1)
        raise StepFailed(f"the job did not finish in {int(timeout)} s")

    def all_media(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        while len(items) < self.args.max_media_read:
            page = self.get(f"{self.path}/media", params={"limit": 100, "offset": len(items)})
            items += page["items"]
            if len(items) >= page["total"] or not page["items"]:
                break
        return items

    # -- steps ------------------------------------------------------------
    def login(self) -> str:
        answer = self.client.post("/api/v1/auth/login",
                                  json={"email": self.creds["email"], "password": self.creds["password"]})
        if answer.status_code != 200:
            raise StepFailed(f"sign-in of the pilot member answered {answer.status_code}")
        me = answer.json()
        self.client.headers["X-CSRF-Token"] = me["csrf_token"]
        self.org = me["memberships"][0]["organization_id"]
        brands = self.get(f"/api/v1/orgs/{self.org}/brands")["items"]
        brand = next((b for b in brands if self.args.brand in (b["slug"], b["id"])), None)
        if brand is None:
            raise StepFailed("the brand was not found among the member's brands")
        self.path = f"/api/v1/orgs/{self.org}/brands/{brand['id']}/instagram"
        try:
            self.run["app_version"] = self.client.get("/api/v1/health").json().get("version")
        except (httpx.HTTPError, ValueError):
            self.run["app_version"] = None
        return "signed in as the pilot member; brand found"

    def connection(self) -> str:
        conn = self.get(self.path)
        self.run["connection"], self.run["mode"] = conn, conn.get("mode")
        if conn["status"] != "connected":
            raise StepFailed(f"status is '{conn['status']}': authorize the account in the browser first")
        if conn["source"] != conn["mode"]:
            raise StepFailed(f"the connection was made in {conn['source']} mode, the stack runs {conn['mode']}")
        if "instagram_basic" not in conn["scopes"]:
            raise StepFailed("instagram_basic was not granted")
        if not conn["insights_permission"]:
            self.run["warnings"].append("instagram_manage_insights was not granted: no insights will come back")
        summary = rep.connection_summary(conn, self.redact)
        return (f"{conn['mode']} mode, connected as {summary['username']}, permissions "
                f"{', '.join(summary['permissions_granted'])}")

    def quick_sync(self) -> str:
        answer = self.client.post(f"{self.path}/sync")
        if answer.status_code not in (200, 201):
            raise StepFailed(f"starting the sync answered {answer.status_code}")
        job = self.wait_job(answer.json()["job_id"], self.args.sync_timeout)
        self.run["quick_sync"] = {"job_status": job["status"], "attempts": job.get("attempt"),
                                  "error": rep.scrub_text(json.dumps(job["error"], sort_keys=True)) if job.get("error") else None}
        if job["status"] != "succeeded":
            raise StepFailed(f"the sync job ended '{job['status']}'")
        self.run["connection"] = self.get(self.path)
        if not self.run["connection"].get("profile"):
            self.run["warnings"].append("the profile was not read by the quick sync")
        return f"job succeeded after {job.get('attempt')} attempt(s)"

    def reels(self) -> str:
        page = self.get(f"{self.path}/media", params={"limit": RECENT, "offset": 0})
        self.run["recent_media"], self.run["reel_window"] = page["items"], RECENT
        self.run["stored_total"] = page["total"]
        rows = rep.reel_rows(page["items"], self.redact)
        if not page["items"]:
            self.run["warnings"].append("no media were stored by the quick sync")
        elif not rows:
            self.run["warnings"].append(f"no Reels among the newest {len(page['items'])} media")
        elif all(not r["metrics_returned"] for r in rows):
            self.run["warnings"].append("no metric came back for any of the recent Reels")
        returned = sum(len(r["metrics_returned"]) for r in rows)
        missing = sum(len(r["metrics_unavailable"]) for r in rows)
        return f"{len(rows)} Reel(s) among the newest {len(page['items'])}; {returned} metric values, {missing} unavailable"

    def history(self) -> str:
        body = {"max_items": self.args.max_items} if self.args.max_items else {}
        started = self.client.post(f"{self.path}/history", json=body)
        if started.status_code not in (200, 201):
            raise StepFailed(f"starting the import answered {started.status_code}")
        deadline, view, timed_out = time.monotonic() + self.args.timeout, {}, True
        while time.monotonic() < deadline:
            view = self.get(f"{self.path}/history")
            if view["import"] and view["import"]["status"] not in ACTIVE:
                timed_out = False
                break
            time.sleep(1)
        self.run["history_view"] = view
        summary = rep.history_summary(view)
        ok, verdict = rep.history_verdict(summary, timed_out)
        imported = summary["import"] or {}
        for gap in (summary["coverage"] or {}).get("gaps", []):
            if gap["code"] in ("provider_count_mismatch", "insights_permission_not_granted"):
                self.run["warnings"].append(f"coverage gap: {gap['code']} ({gap['count']})")
        self.run["all_media"] = self.all_media()
        facts = (f"seen {imported.get('items_seen')}, new {imported.get('items_new')}, updated {imported.get('items_updated')},"
                 f" skipped {imported.get('items_skipped')}, rate-limit hits {imported.get('rate_limit_hits')},"
                 f" oldest {imported.get('oldest_posted_at')}")
        if not ok:
            raise StepFailed(f"{verdict}; {facts}")
        return f"{verdict}; {facts}"

    def finish(self) -> int:
        """Build, check and write the report. This is the last step."""
        now = datetime.now(UTC)
        self.run["generated_utc"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.run["graph_version"] = os.environ.get("GLOWLABS_META_GRAPH_VERSION") or "v27.0"
        self.run["graph_version_source"] = (
            "from GLOWLABS_META_GRAPH_VERSION of this shell, else the default; the API does not report it")
        info = _read_json(PILOT_DIR / "pilot.json")
        self.run["schema_revision"] = info.get("schema_revision", "unknown")
        self.run["schema_checked_utc"] = info.get("checked_utc", "unknown")
        started = time.monotonic()
        self.run.setdefault("all_media", self.run.get("recent_media") or [])
        report = rep.build_report(self.run, self.redact)
        hits = rep.find_secret_like(report)
        detail = "no secret-looking field or value" if not hits else f"secret-looking content at {', '.join(hits[:5])}"
        report["steps"].append({"name": "report", "status": "FAIL" if hits else "PASS",
                                "duration_s": round(time.monotonic() - started, 1), "detail": detail})
        report["overall"] = rep.overall(report["steps"])
        print(f"{report['steps'][-1]['status']}  report: {detail}", flush=True)
        if hits:
            print("The report was NOT written.", flush=True)
            return 1
        stamp = now.strftime("%Y%m%dT%H%M%SZ")
        PILOT_DIR.mkdir(parents=True, exist_ok=True)
        (PILOT_DIR / f"smoke-{stamp}.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (PILOT_DIR / f"smoke-{stamp}.md").write_text(rep.render_markdown(report), encoding="utf-8")
        print(f"OVERALL {report['overall']}  report: .local/pilot/smoke-{stamp}.json and .md", flush=True)
        return 0 if report["overall"] == "PASS" else 1


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:3300", help="the web address of the pilot stack")
    parser.add_argument("--brand", default=None, help="brand slug or id (default: the seeded pilot brand)")
    parser.add_argument("--max-items", type=int, default=50, help="media one import run may read; 0: the server's default")
    parser.add_argument("--timeout", type=float, default=900, help="seconds to wait for the import to settle")
    parser.add_argument("--sync-timeout", type=float, default=300, help="seconds to wait for the quick sync")
    parser.add_argument("--max-media-read", type=int, default=2000, help="most stored media read for the tables")
    parser.add_argument("--skip-history", action="store_true", help="do not start the history import")
    parser.add_argument("--redact", action="store_true", help="replace usernames, media ids and the brand by placeholders")
    args = parser.parse_args()
    if not args.base_url.startswith("http://127.0.0.1:") and not args.base_url.startswith("http://localhost:"):
        sys.exit("Refusing: this test only talks to the pilot stack on localhost.")
    creds = _read_json(PILOT_DIR / "credentials.json")
    if not creds.get("email") or not creds.get("password"):
        print("Cannot start: .local/pilot/credentials.json is missing; run scripts\\pilot_db.ps1.", flush=True)
        sys.exit(2)
    args.brand = args.brand or creds.get("brand_slug", "pilot-brand")
    smoke = Smoke(args, creds)
    try:
        smoke.client.get("/api/v1/health").raise_for_status()
    except httpx.HTTPError:
        print(f"Cannot start: no answer from {args.base_url}; is the stack running? scripts\\pilot.ps1 status", flush=True)
        sys.exit(2)
    smoke.step("login", smoke.login)
    if smoke.failed:
        for name in ("connection", "quick_sync", "reels", "history"):
            smoke.skip(name, "login failed")
    else:
        smoke.step("connection", smoke.connection)
        if smoke.failed:
            for name in ("quick_sync", "reels", "history"):
                smoke.skip(name, "no usable connection")
        else:
            smoke.step("quick_sync", smoke.quick_sync)
            smoke.step("reels", smoke.reels)
            if args.skip_history:
                smoke.skip("history", "--skip-history")
            else:
                smoke.step("history", smoke.history)
    sys.exit(smoke.finish())


if __name__ == "__main__":
    main()
