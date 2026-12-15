"""Pure report logic of scripts/pilot_smoke.py: no network, no files.

Everything here takes the JSON the GlowLabs API already returned (connection,
media, history view) and builds the report. The report is built from an
allow-list of fields, so a field the API may add later (or a token that must
never be there) cannot end up in it; ``find_secret_like`` is a second check on
the finished report.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

SCHEMA = "pilot-smoke.v1"
MEDIA_FIELDS = ("caption", "permalink", "posted_at", "media_type", "media_product_type")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_LONG = re.compile(r"[A-Za-z0-9+/_=-]{40,}")
_TOKEN = re.compile(r"\bEAA[A-Za-z0-9]{15,}|\beyJ[A-Za-z0-9_-]{10,}\.")
_SECRET_KEY = re.compile(r"(?i)token|secret|password|cookie|csrf|authorization|ciphertext|api_?key|access_key|digest")


class Redactor:
    """Stable placeholders: the same value always gets the same one."""

    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled
        self._seen: dict[str, dict[str, str]] = {}

    def register(self, kind: str, values: list[str]) -> None:
        for value in values:
            self(kind, value)

    def __call__(self, kind: str, value: str | None) -> str | None:
        if not self.enabled or value is None:
            return value
        table = self._seen.setdefault(kind, {})
        if value not in table:
            table[value] = f"{kind}-{len(table) + 1:03d}"
        return table[value]


def scrub_text(value: Any) -> str | None:
    """A message from the server or the provider: e-mail addresses and
    token-like strings removed, length bounded."""
    if value is None:
        return None
    text = _TOKEN.sub("[removed]", _EMAIL.sub("[email]", str(value)))
    return _LONG.sub("[removed]", text)[:300]


def find_secret_like(node: Any, path: str = "$") -> list[str]:
    """Paths (never values) of anything in ``node`` that looks like a secret:
    a key named like one, an e-mail address, a token or a long opaque string."""
    hits: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            here = f"{path}.{key}"
            if _SECRET_KEY.search(str(key)):
                hits.append(here)
            hits += find_secret_like(value, here)
    elif isinstance(node, (list, tuple)):
        for index, value in enumerate(node):
            hits += find_secret_like(value, f"{path}[{index}]")
    elif isinstance(node, str) and (_EMAIL.search(node) or _TOKEN.search(node) or _LONG.search(node)):
        hits.append(path)
    return hits


def type_key(item: dict[str, Any]) -> str:
    return f"{item.get('media_type') or 'unknown'}/{item.get('media_product_type') or 'unknown'}"


def metric_state(item: dict[str, Any]) -> tuple[list[str], dict[str, str]]:
    """(metrics that came back, {metric: stored reason} for those that did not)."""
    metrics = item.get("metrics") or {}
    unavailable = dict(item.get("unavailable") or {})
    came = sorted(name for name, value in metrics.items() if value is not None)
    missing = {name: str(unavailable.get(name, "no_reason_stored")) for name in metrics if metrics[name] is None}
    for name, reason in unavailable.items():
        if name not in metrics:
            missing[name] = str(reason)
    return came, dict(sorted(missing.items()))


def _newest_first(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(items, key=lambda i: (i.get("posted_at") or "", str(i.get("ig_media_id"))), reverse=True)


def reel_rows(items: list[dict[str, Any]], redact: Redactor) -> list[dict[str, Any]]:
    reels = _newest_first([i for i in items if i.get("media_product_type") == "REELS"])
    redact.register("media", [str(r["ig_media_id"]) for r in reels])
    rows = []
    for reel in reels:
        came, missing = metric_state(reel)
        rows.append({"media_id": redact("media", str(reel["ig_media_id"])), "posted_at": reel.get("posted_at"),
                     "metrics_returned": came, "metrics_unavailable": missing,
                     "fields_missing": [f for f in MEDIA_FIELDS if reel.get(f) in (None, "")]})
    return rows


def field_presence(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Per media type: how many items, and how many carry each field."""
    out: dict[str, Any] = {}
    for key in sorted({type_key(i) for i in items}):
        group = [i for i in items if type_key(i) == key]
        out[key] = {"items": len(group),
                    "fields": {f: sum(1 for i in group if i.get(f) not in (None, "")) for f in MEDIA_FIELDS}}
    return out


def metric_availability(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Per metric: items where it came back / did not, the stored reasons, and
    the same split per media type."""
    table: dict[str, dict[str, Any]] = {}
    for item in items:
        came, missing = metric_state(item)
        key = type_key(item)
        for name in came + list(missing):
            row = table.setdefault(name, {"available": 0, "unavailable": 0, "reasons": Counter(), "by_type": {}})
            split = row["by_type"].setdefault(key, {"available": 0, "unavailable": 0})
            if name in missing:
                row["unavailable"] += 1
                split["unavailable"] += 1
                row["reasons"][missing[name]] += 1
            else:
                row["available"] += 1
                split["available"] += 1
    return {name: {**row, "reasons": dict(sorted(row["reasons"].items())),
                   "by_type": dict(sorted(row["by_type"].items()))} for name, row in sorted(table.items())}


def connection_summary(conn: dict[str, Any], redact: Redactor) -> dict[str, Any]:
    profile = conn.get("profile") or {}
    return {
        "status": conn.get("status"), "mode": conn.get("mode"), "source": conn.get("source"),
        "username": redact("account", conn.get("username")),
        "permissions_granted": sorted(conn.get("scopes") or []),
        "insights_permission": bool(conn.get("insights_permission")),
        "connected_via_invitation": bool(conn.get("connected_via_invitation")),
        "profile": {k: profile.get(k) for k in ("followers_count", "follows_count", "media_count")},
        "profile_unavailable": dict(sorted((profile.get("unavailable") or {}).items())),
        "last_error": scrub_text(conn.get("last_error")),
    }


_IMPORT_FIELDS = ("status", "pause_reason", "error_code", "runs", "item_limit", "page_size", "exhausted",
                  "pages_done", "run_items", "items_seen", "items_new", "items_updated", "items_skipped",
                  "rate_limit_hits", "provider_media_count", "progress_percent", "oldest_posted_at",
                  "newest_posted_at", "resumable")


def history_summary(view: dict[str, Any] | None) -> dict[str, Any]:
    """Progress, counts, rate-limit hits, gaps (with codes), pause or failure reason."""
    if not view or not view.get("import"):
        return {"import": None, "coverage": None}
    coverage = view.get("coverage") or {}
    return {
        "import": {f: view["import"].get(f) for f in _IMPORT_FIELDS},
        "coverage": {
            "stored_total": coverage.get("stored_total"),
            "provider_media_count": coverage.get("provider_media_count"),
            "oldest_posted_at": coverage.get("oldest_posted_at"),
            "newest_posted_at": coverage.get("newest_posted_at"),
            "by_product_type": dict(sorted((coverage.get("by_product_type") or {}).items())),
            "gaps": sorted(({"code": g["code"], "count": g.get("count")} for g in coverage.get("gaps") or []),
                           key=lambda g: g["code"]),
            "unavailable": sorted(({"metric": u["metric"], "reason": u["reason"], "count": u["count"]}
                                   for u in coverage.get("unavailable") or []),
                                  key=lambda u: (u["metric"], u["reason"])),
        },
    }


def history_verdict(summary: dict[str, Any], timed_out: bool) -> tuple[bool, str]:
    """PASS for completed, or paused at the item limit (resumable by design)."""
    imported = summary.get("import")
    if timed_out:
        return False, "did not settle before the timeout"
    if not imported:
        return False, "no import was recorded"
    status, reason = imported["status"], imported.get("pause_reason")
    if status == "completed":
        return True, "completed"
    if status == "paused" and reason == "item_limit":
        return True, "paused at the item limit (resumable)"
    why = reason or imported.get("error_code") or "no reason given"
    return False, f"{status}: {why}"


def overall(steps: list[dict[str, Any]]) -> str:
    return "FAIL" if any(s["status"] == "FAIL" for s in steps) else "PASS"


def build_report(run: dict[str, Any], redact: Redactor) -> dict[str, Any]:
    """``run`` is what the runner collected; every value in the result is
    taken field by field from it."""
    all_media = run.get("all_media") or []
    redact.register("media", [str(i["ig_media_id"]) for i in _newest_first(all_media)])
    history = history_summary(run.get("history_view"))
    coverage = history["coverage"] or {}
    profile = (run.get("connection") or {}).get("profile") or {}
    return {
        "schema": SCHEMA, "generated_utc": run["generated_utc"], "redacted": redact.enabled,
        "environment": {
            "mode": run.get("mode"), "graph_version": run.get("graph_version"),
            "graph_version_source": run.get("graph_version_source"),
            "schema_revision": run.get("schema_revision"), "schema_checked_utc": run.get("schema_checked_utc"),
            "app_version": run.get("app_version"),
        },
        "brand": redact("brand", run.get("brand_slug")),
        "steps": [dict(s) for s in run["steps"]],
        "connection": connection_summary(run.get("connection") or {}, redact) if run.get("connection") else None,
        "quick_sync": run.get("quick_sync"),
        "reels": {"window": run.get("reel_window"), "items": reel_rows(run.get("recent_media") or [], redact)},
        "provider": {
            "media_read": len(all_media),
            "field_presence": field_presence(all_media),
            "metric_availability": metric_availability(all_media),
            "counts": {
                "stored_total": coverage.get("stored_total", run.get("stored_total")),
                "provider_media_count_in_coverage": coverage.get("provider_media_count"),
                "provider_media_count_in_profile": profile.get("media_count"),
                "by_product_type": coverage.get("by_product_type", {}),
            },
            "gaps": coverage.get("gaps", []),
            "unavailable_by_reason": coverage.get("unavailable", []),
        },
        "history": history["import"],
        "warnings": sorted(set(run.get("warnings") or [])),
        "overall": overall(run["steps"]),
    }


def render_markdown(report: dict[str, Any]) -> str:
    env, out = report["environment"], []
    add = out.append
    add(f"# Pilot smoke report: {report['overall']}")
    add("")
    add(f"- Generated (UTC): {report['generated_utc']}")
    add(f"- Mode: {env['mode']}; Graph API version: {env['graph_version']} ({env['graph_version_source']})")
    add(f"- Schema revision: {env['schema_revision']} (recorded {env['schema_checked_utc']}); app {env['app_version']}")
    add(f"- Brand: {report['brand']}; redacted: {'yes' if report['redacted'] else 'no'}")
    add("")
    add("## Steps")
    add("")
    add("| Step | Result | Seconds | Detail |")
    add("| --- | --- | --- | --- |")
    for s in report["steps"]:
        add(f"| {s['name']} | {s['status']} | {s['duration_s']} | {s['detail']} |")
    conn = report["connection"]
    if conn:
        add("")
        add("## Connection")
        add("")
        add(f"- Status {conn['status']}, source {conn['source']}, account {conn['username']}")
        add(f"- Permissions granted: {', '.join(conn['permissions_granted']) or 'none'};"
            f" insights permission: {'yes' if conn['insights_permission'] else 'no'}")
        p = conn["profile"]
        add(f"- Profile: followers {p['followers_count']}, follows {p['follows_count']}, media_count {p['media_count']}")
        for name, reason in conn["profile_unavailable"].items():
            add(f"- Profile field unavailable: {name} ({reason})")
    reels = report["reels"]
    add("")
    add(f"## Recent Reels (newest {reels['window']} media)")
    add("")
    if reels["items"]:
        add("| Reel | Posted | Metrics returned | Unavailable (stored reason) |")
        add("| --- | --- | --- | --- |")
        for r in reels["items"]:
            missing = "; ".join(f"{k}: {v}" for k, v in r["metrics_unavailable"].items()) or "none"
            add(f"| {r['media_id']} | {r['posted_at']} | {', '.join(r['metrics_returned']) or 'none'} | {missing} |")
    else:
        add("No Reels among them.")
    prov = report["provider"]
    add("")
    add(f"## What the provider returned ({prov['media_read']} media read)")
    add("")
    add("Field presence per media type (items carrying the field):")
    add("")
    add("| Type | Items | " + " | ".join(MEDIA_FIELDS) + " |")
    add("| --- | --- | " + " | ".join("---" for _ in MEDIA_FIELDS) + " |")
    for key, row in prov["field_presence"].items():
        add(f"| {key} | {row['items']} | " + " | ".join(str(row["fields"][f]) for f in MEDIA_FIELDS) + " |")
    add("")
    add("Metric availability:")
    add("")
    add("| Metric | Available | Unavailable | Reasons | By type (avail/unavail) |")
    add("| --- | --- | --- | --- | --- |")
    for name, row in prov["metric_availability"].items():
        reasons = ", ".join(f"{k} x{v}" for k, v in row["reasons"].items()) or "-"
        split = ", ".join(f"{k} {v['available']}/{v['unavailable']}" for k, v in row["by_type"].items())
        add(f"| {name} | {row['available']} | {row['unavailable']} | {reasons} | {split} |")
    c = prov["counts"]
    add("")
    add(f"Counts: stored {c['stored_total']}; provider media_count {c['provider_media_count_in_coverage']}"
        f" (coverage) / {c['provider_media_count_in_profile']} (profile); by product type {c['by_product_type']}.")
    add("")
    add("Gaps: " + ("; ".join(f"{g['code']} ({'-' if g['count'] is None else g['count']})" for g in prov["gaps"]) or "none"))
    h = report["history"]
    add("")
    add("## History import")
    add("")
    if h:
        add(f"- Status {h['status']}, pause reason {h['pause_reason']}, error {h['error_code']}, runs {h['runs']},"
            f" limit {h['item_limit']}, page size {h['page_size']}, exhausted {h['exhausted']}")
        add(f"- Pages {h['pages_done']}; seen {h['items_seen']}, new {h['items_new']}, updated {h['items_updated']},"
            f" skipped {h['items_skipped']}; rate-limit hits {h['rate_limit_hits']}; progress {h['progress_percent']}%")
        add(f"- Oldest accessible {h['oldest_posted_at']}; newest {h['newest_posted_at']}")
    else:
        add("Not run.")
    if report["warnings"]:
        add("")
        add("## Warnings")
        add("")
        out.extend(f"- {w}" for w in report["warnings"])
    add("")
    add(f"Overall: {report['overall']}")
    return "\n".join(out) + "\n"
