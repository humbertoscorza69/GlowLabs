"""Pure report logic of scripts/pilot_smoke_report.py, on fixture API payloads.
No database, no network, no stack."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import pilot_smoke_report as rep  # noqa: E402


def media(mid, kind="VIDEO", product="REELS", posted="2026-12-05T10:00:00Z", metrics=None, unavailable=None,
          caption="c", permalink="https://www.instagram.com/reel/X/"):
    return {"id": "00000000-0000-0000-0000-000000000001", "ig_media_id": mid, "caption": caption,
            "media_type": kind, "media_product_type": product, "permalink": permalink, "posted_at": posted,
            "metrics": metrics or {}, "unavailable": unavailable or {}, "source": "mock", "synced_at": posted}


REEL_A = media("111", metrics={"reach": 5400.0, "views": 7300.0, "saved": None},
               unavailable={"saved": "not_returned"})
REEL_B = media("222", posted="2026-12-06T10:00:00Z", metrics={"reach": None, "views": None},
               unavailable={"reach": "permission_missing", "views": "permission_missing"})
POST = media("333", "IMAGE", "FEED", posted="2026-12-02T09:00:00Z", caption=None,
             metrics={"like_count": 97.0, "reach": 1900.0}, unavailable={})
ALBUM = media("444", "CAROUSEL_ALBUM", "FEED", posted="2026-11-28T09:00:00Z",
              metrics={"like_count": None, "reach": None},
              unavailable={"like_count": "not_returned", "reach": "inside_album"})
ITEMS = [REEL_A, REEL_B, POST, ALBUM]

CONNECTION = {"brand_id": "b", "mode": "live", "status": "connected", "source": "live", "read_only": True,
              "ig_user_id": "17841", "username": "owner.test.account", "candidates": [],
              "scopes": ["instagram_manage_insights", "instagram_basic"], "insights_permission": True,
              "token_expires_at": None, "token_expiry_known": False,
              "profile": {"name": "Somebody", "followers_count": 10, "follows_count": 2, "media_count": 140,
                          "unavailable": {"follows_count": "not_returned"}},
              "connected_via_invitation": False, "last_error": "failed for me@example.com with EAAB" + "x" * 30,
              "token_ciphertext": "SECRET-BYTES", "access_token": "SHOULD-NEVER-APPEAR"}

PAUSED = {
    "import": {"id": "i", "status": "paused", "pause_reason": "item_limit", "error_code": None, "job_id": "j",
               "job_status": "succeeded", "runs": 1, "item_limit": 50, "page_size": 25, "exhausted": False,
               "pages_done": 2, "run_items": 50, "items_seen": 50, "items_new": 48, "items_updated": 2,
               "items_skipped": 0, "rate_limit_hits": 1, "provider_media_count": 140, "oldest_posted_at": "2026-01-01T00:00:00Z",
               "newest_posted_at": "2026-12-10T12:00:00Z", "progress_percent": 35, "resumable": True,
               "created_at": "x", "started_at": "x", "updated_at": "x", "finished_at": None},
    "coverage": {"stored_total": 50, "oldest_posted_at": "2026-01-01T00:00:00Z", "newest_posted_at": "2026-12-10T12:00:00Z",
                 "provider_media_count": 140, "by_product_type": {"REELS": 17, "FEED": 33},
                 "unavailable": [{"metric": "views", "reason": "permission_missing", "count": 3},
                                 {"metric": "reach", "reason": "inside_album", "count": 1}],
                 "gaps": [{"code": "not_exhausted", "count": None}, {"code": "provider_count_mismatch", "count": 90}]},
}


def run_for(steps=None, **extra):
    base = {"generated_utc": "2026-12-15T10:00:00Z", "mode": "live", "graph_version": "v27.0",
            "graph_version_source": "default", "schema_revision": "0017", "schema_checked_utc": "t",
            "app_version": "0.1", "brand_slug": "pilot-brand", "connection": CONNECTION,
            "recent_media": ITEMS, "reel_window": 25, "all_media": ITEMS, "history_view": PAUSED,
            "steps": steps or [{"name": "login", "status": "PASS", "duration_s": 0.1, "detail": "ok"}],
            "warnings": ["b warning", "a warning", "b warning"], "quick_sync": {"job_status": "succeeded"}}
    base.update(extra)
    return base


def test_reels_list_metrics_returned_and_unavailable_with_reason():
    rows = rep.reel_rows(ITEMS, rep.Redactor(False))
    assert [r["media_id"] for r in rows] == ["222", "111"]  # newest first, Reels only
    assert rows[1]["metrics_returned"] == ["reach", "views"]
    assert rows[1]["metrics_unavailable"] == {"saved": "not_returned"}
    assert rows[0]["metrics_returned"] == []
    assert rows[0]["metrics_unavailable"] == {"reach": "permission_missing", "views": "permission_missing"}


def test_metric_without_stored_reason_is_reported_as_such():
    came, missing = rep.metric_state(media("5", metrics={"reach": None}))
    assert came == [] and missing == {"reach": "no_reason_stored"}


def test_field_presence_per_media_type():
    table = rep.field_presence(ITEMS)
    assert list(table) == ["CAROUSEL_ALBUM/FEED", "IMAGE/FEED", "VIDEO/REELS"]  # sorted, deterministic
    assert table["VIDEO/REELS"]["items"] == 2 and table["VIDEO/REELS"]["fields"]["caption"] == 2
    assert table["IMAGE/FEED"]["fields"]["caption"] == 0  # caption missing for the image
    assert table["IMAGE/FEED"]["fields"]["permalink"] == 1


def test_metric_availability_table():
    table = rep.metric_availability(ITEMS)
    assert list(table) == sorted(table)
    reach = table["reach"]
    assert (reach["available"], reach["unavailable"]) == (2, 2)
    assert reach["reasons"] == {"inside_album": 1, "permission_missing": 1}
    assert reach["by_type"]["VIDEO/REELS"] == {"available": 1, "unavailable": 1}
    assert table["like_count"]["by_type"]["CAROUSEL_ALBUM/FEED"] == {"available": 0, "unavailable": 1}


def test_paused_import_is_summarized_with_counts_rate_limits_and_gaps():
    summary = rep.history_summary(PAUSED)
    imported = summary["import"]
    assert (imported["items_new"], imported["items_updated"], imported["items_seen"], imported["items_skipped"]) == (48, 2, 50, 0)
    assert imported["rate_limit_hits"] == 1 and imported["oldest_posted_at"] == "2026-01-01T00:00:00Z"
    assert [g["code"] for g in summary["coverage"]["gaps"]] == ["not_exhausted", "provider_count_mismatch"]
    assert "created_at" not in imported  # allow-list: only what the report needs
    ok, why = rep.history_verdict(summary, False)
    assert ok and "item limit" in why


def test_history_verdicts():
    def view(status, reason=None, error=None):
        return {"import": {**PAUSED["import"], "status": status, "pause_reason": reason, "error_code": error},
                "coverage": PAUSED["coverage"]}
    assert rep.history_verdict(rep.history_summary(view("completed")), False)[0]
    assert not rep.history_verdict(rep.history_summary(view("paused", "attempts_exhausted")), False)[0]
    failed = rep.history_verdict(rep.history_summary(view("failed", None, "meta_token_invalid")), False)
    assert not failed[0] and "meta_token_invalid" in failed[1]
    assert not rep.history_verdict(rep.history_summary(PAUSED), True)[0]  # timed out
    assert not rep.history_verdict(rep.history_summary({"import": None, "coverage": {}}), False)[0]


def test_overall_is_fail_when_any_step_fails_and_skips_do_not_fail():
    ok = {"name": "a", "status": "PASS"}
    assert rep.overall([ok, {"name": "b", "status": "SKIP"}]) == "PASS"
    assert rep.overall([ok, {"name": "b", "status": "FAIL"}]) == "FAIL"


def test_report_has_no_token_fields_secrets_or_email_addresses():
    report = rep.build_report(run_for(), rep.Redactor(False))
    text = json.dumps(report)
    for needle in ("SECRET-BYTES", "SHOULD-NEVER-APPEAR", "token_ciphertext", "access_token", "me@example.com",
                   "Somebody", "EAAB"):
        assert needle not in text
    assert rep.find_secret_like(report) == []
    assert "[email]" in report["connection"]["last_error"]
    assert report["warnings"] == ["a warning", "b warning"]  # sorted, de-duplicated


def test_secret_detector_flags_keys_values_and_emails_but_not_ids_or_dates():
    assert rep.find_secret_like({"access_token": "x"}) == ["$.access_token"]
    assert rep.find_secret_like({"a": ["me@example.com"]}) == ["$.a[0]"]
    assert rep.find_secret_like({"a": "EAAB" + "q" * 30}) == ["$.a"]
    assert rep.find_secret_like({"a": "eyJhbGciOiJIUzI1NiJ9.payload"}) == ["$.a"]
    assert rep.find_secret_like({"a": "A" * 64}) == ["$.a"]
    assert rep.find_secret_like({"id": "17841000000000003", "when": "2026-12-15T10:00:00Z", "reason": "inside_album",
                                 "csrf_token": 1}) == ["$.csrf_token"]


def test_redaction_is_stable_and_hides_username_media_and_brand():
    redact = rep.Redactor(True)
    report = rep.build_report(run_for(), redact)
    text = json.dumps(report)
    for needle in ("owner.test.account", "111", "222", "333", "444", "pilot-brand"):
        assert needle not in text
    assert report["connection"]["username"] == "account-001" and report["brand"] == "brand-001"
    assert [r["media_id"] for r in report["reels"]["items"]] == ["media-001", "media-002"] or \
        {r["media_id"] for r in report["reels"]["items"]} <= {f"media-{n:03d}" for n in range(1, 5)}
    # The same value, the same placeholder, in a second build.
    again = rep.build_report(run_for(), rep.Redactor(True))
    assert json.dumps(again, sort_keys=True) == json.dumps(report, sort_keys=True)
    assert redact("media", "222") == redact("media", "222")
    assert rep.Redactor(False)("media", "222") == "222"


def test_unredacted_report_keeps_ids_and_username():
    report = rep.build_report(run_for(), rep.Redactor(False))
    assert report["connection"]["username"] == "owner.test.account"
    assert report["brand"] == "pilot-brand"
    assert report["redacted"] is False


def test_report_counts_against_provider_media_count_and_environment():
    report = rep.build_report(run_for(), rep.Redactor(False))
    counts = report["provider"]["counts"]
    assert counts["stored_total"] == 50 and counts["provider_media_count_in_coverage"] == 140
    assert counts["provider_media_count_in_profile"] == 140
    assert report["environment"] == {"mode": "live", "graph_version": "v27.0", "graph_version_source": "default",
                                     "schema_revision": "0017", "schema_checked_utc": "t", "app_version": "0.1"}
    assert report["provider"]["gaps"][1] == {"code": "provider_count_mismatch", "count": 90}
    assert report["provider"]["unavailable_by_reason"][0]["metric"] == "reach"  # sorted by metric


def test_report_without_history_or_connection_still_builds():
    run = run_for(history_view=None, connection=None, all_media=[], recent_media=[])
    report = rep.build_report(run, rep.Redactor(False))
    assert report["history"] is None and report["connection"] is None
    assert report["reels"]["items"] == [] and report["provider"]["media_read"] == 0
    assert "Not run." in rep.render_markdown(report)


def test_markdown_lists_steps_reels_tables_and_overall_line():
    steps = [{"name": "login", "status": "PASS", "duration_s": 0.1, "detail": "ok"},
             {"name": "history", "status": "FAIL", "duration_s": 3.0, "detail": "failed: meta_token_invalid"}]
    report = rep.build_report(run_for(steps=steps), rep.Redactor(False))
    md = rep.render_markdown(report)
    assert md.startswith("# Pilot smoke report: FAIL")
    assert "| history | FAIL |" in md and "| 222 |" in md and "permission_missing" in md
    assert "Gaps: not_exhausted (-); provider_count_mismatch (90)" in md
    assert md.rstrip().endswith("Overall: FAIL")
    assert rep.find_secret_like(report) == []


def test_scrub_text_removes_emails_and_tokens_and_bounds_length():
    assert rep.scrub_text(None) is None
    assert rep.scrub_text("a@b.co said hi") == "[email] said hi"
    assert "EAAB" not in rep.scrub_text("tok EAAB" + "z" * 40)
    assert len(rep.scrub_text("x " * 500)) == 300
