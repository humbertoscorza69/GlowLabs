"""The historical import without a database and without a network: the
paging loop against the built-in mock, page and result validation, the
coverage gaps, and the live client's media paging with an injected fetch."""

import copy
from datetime import UTC, datetime

import pytest

from glowlabs.domain import instagram_history as h
from glowlabs.integrations.meta.api import LiveMeta, MediaPage, MetaError, classify_error
from glowlabs.integrations.meta.mock import HISTORY_ACCOUNT, HISTORY_MEDIA, MockMeta
from glowlabs.worker import instagram_handler

IG = HISTORY_ACCOUNT["id"]
BOTH = ["instagram_basic", "instagram_manage_insights"]


def walk(scenario="history", *, until=None, page_size=25, remaining=2000, attempt=1, meta=None):
    pages: list[dict] = []
    meta = meta or MockMeta(dialog_url="", redirect_uri="", attempt=attempt)
    result = h.run_history(meta, f"mock-token-{scenario}", IG, BOTH, until, page_size, remaining, pages.append)
    return result, pages


def epoch(item) -> int:
    return int(h.parse_timestamp(item["timestamp"]).timestamp())


def test_a_clean_walk_reads_every_media_page_by_page():
    result, pages = walk()
    assert h.result_problem(result) is None
    assert (result["exhausted"], result["pause_reason"], result["pages"], result["items"]) == (True, None, 6, 137)
    assert [len(p["items"]) for p in pages] == [25, 25, 25, 25, 25, 12]
    assert [p["index"] for p in pages] == list(range(6))
    assert all(p["provider_media_count"] == 140 and p["skipped"] == 0 for p in pages)
    assert [p["has_more"] for p in pages] == [True] * 5 + [False] and pages[-1]["next_cursor"] is None
    for index, page in enumerate(pages):
        assert h.page_problem(page, expected_index=index) is None
    ids = [i["ig_media_id"] for p in pages for i in p["items"]]
    assert ids == [m["id"] for m in HISTORY_MEDIA] and len(set(ids)) == 137
    items = [i for p in pages for i in p["items"]]
    old = [i for i in items if h.parse_timestamp(i["timestamp"]) < datetime(2024, 12, 10, tzinfo=UTC)]
    assert old and all(i["unavailable"]["reach"] == "not_returned_by_api" for i in old)
    assert items[0]["metrics"]["reach"] is not None and "mock-token" not in repr(pages)
    assert sum(1 for i in items if i["metrics"]["like_count"] is None) == 14


def test_until_starts_below_the_oldest_stored_and_the_limit_pauses():
    start = HISTORY_MEDIA[50]
    result, pages = walk(until=epoch(start) + 1, page_size=10, remaining=30)
    assert pages[0]["items"][0]["ig_media_id"] == start["id"]  # the overlap is one item, deduplicated later
    assert (result["exhausted"], result["pause_reason"], result["items"]) == (False, "item_limit", 30)
    assert [len(p["items"]) for p in pages] == [10, 10, 10] and pages[-1]["has_more"] is True
    result, pages = walk(until=epoch(HISTORY_MEDIA[-1]) + 1)
    assert result["exhausted"] and [i["ig_media_id"] for i in pages[0]["items"]] == [HISTORY_MEDIA[-1]["id"]]


def test_rate_limit_on_the_third_page_of_the_first_attempt_only():
    pages: list[dict] = []
    with pytest.raises(MetaError) as exc:
        h.run_history(MockMeta(dialog_url="", redirect_uri=""), "mock-token-history-rate", IG, BOTH,
                      None, 25, 2000, pages.append)
    assert (exc.value.code, exc.value.retryable, exc.value.retry_after_seconds) == ("meta_rate_limited", True, 1)
    assert len(pages) == 2
    assert walk("history-rate", attempt=2)[0]["exhausted"] is True


def test_revoked_access_from_the_third_page_on():
    pages: list[dict] = []
    meta = MockMeta(dialog_url="", redirect_uri="")
    with pytest.raises(MetaError) as exc:
        h.run_history(meta, "mock-token-history-revoked", IG, BOTH, None, 25, 2000, pages.append)
    assert exc.value.code == "meta_token_invalid" and not exc.value.retryable and len(pages) == 2
    with pytest.raises(MetaError):
        meta.media_insights("mock-token-history-revoked", HISTORY_MEDIA[0]["id"], ("reach",))


class Scripted(MockMeta):
    def __init__(self, pages):
        super().__init__(dialog_url="", redirect_uri="")
        self.script = list(pages)

    def list_media_page(self, token, ig_user_id, *, limit, after=None, until=None):
        return self.script.pop(0)


def test_items_without_id_or_timestamp_are_skipped_and_an_empty_page_ends_the_walk():
    good = dict(HISTORY_MEDIA[1])
    meta = Scripted([
        MediaPage(items=[good, {"caption": "no id"}, dict(good, id="x2", timestamp="yesterday"),
                         dict(good, id="x3", timestamp=None)], next_cursor="c1"),
        MediaPage(items=[], next_cursor="c2"),
    ])
    result, pages = walk(meta=meta)
    assert pages[0]["skipped"] == 3 and [i["ig_media_id"] for i in pages[0]["items"]] == [good["id"]]
    assert pages[1] == {"index": 1, "items": [], "has_more": False, "next_cursor": None,
                        "provider_media_count": 140, "skipped": 0, "checkpoint": None}
    assert result["exhausted"] and result["items"] == 1


def test_handler_reports_the_minimum_wait_and_pages_in_order():
    lines: list[dict] = []
    task = {"meta": {"mode": "mock", "graph_version": "v27.0", "token": "mock-token-history-rate",
                     "ig_user_id": IG, "scopes": BOTH},
            "history": {"until": None, "remaining": 2000, "page_size": 25, "attempt": 1}}
    assert instagram_handler.run_history_task(task, lines.append) == 1
    assert [line["type"] for line in lines] == ["page", "page", "error"]
    assert lines[-1] == {"type": "error", "code": "meta_rate_limited", "retryable": True,
                         "retry_after_seconds": 1}
    lines.clear()
    task["history"]["attempt"] = 2
    assert instagram_handler.run_history_task(task, lines.append) == 0
    assert lines[-1]["type"] == "result" and lines[-1]["result"]["items"] == 137
    assert instagram_handler.run_history_task({"meta": {}}, lines.append) == 2


# --- validation -----------------------------------------------------------------------------------


def test_page_problem_rejects_tampering():
    _result, pages = walk()
    page = pages[0]
    assert h.page_problem(page, expected_index=0, max_items=25) is None
    assert h.page_problem(page, expected_index=1) == "invalid_result"
    assert h.page_problem(page, max_items=24) == "invalid_result"
    cases = {
        "not a dict": lambda p: "x",
        "cursor without more": lambda p: p.update(has_more=False),
        "more without cursor": lambda p: p.update(next_cursor=None),
        "long cursor": lambda p: p.update(next_cursor="c" * 2001),
        "negative count": lambda p: p.update(provider_media_count=-1),
        "bad skipped": lambda p: p.update(skipped=-1),
        "duplicate": lambda p: p["items"].append(copy.deepcopy(p["items"][0])),
        "no timestamp": lambda p: p["items"][0].update(timestamp=None),
        "value and reason": lambda p: p["items"][0]["unavailable"].update(reach="request_failed"),
        "too many": lambda p: p.update(items=[dict(copy.deepcopy(p["items"][0]), ig_media_id=f"m{i}")
                                              for i in range(101)]),
        "index bool": lambda p: p.update(index=True),
    }
    for label, change in cases.items():
        tampered = copy.deepcopy(page)
        replaced = change(tampered)
        assert h.page_problem(replaced if isinstance(replaced, str) else tampered) == "invalid_result", label


def test_result_problem():
    result, _ = walk()
    assert h.result_problem(result) is None
    assert h.result_problem({**result, "schema_version": "x"}) == "unexpected_schema_version"
    for change in ({"exhausted": False}, {"pause_reason": "item_limit"}, {"synthetic": False},
                   {"source": "live"}, {"read_only": False}, {"pages": -1}, {"items": "1"},
                   {"pause_reason": "attempts_exhausted", "exhausted": False}):
        assert h.result_problem({**result, **change}) == "invalid_result", change
    assert h.result_problem({**result, "exhausted": False, "pause_reason": "item_limit"}) is None


def gaps(**kw):
    base = dict(has_import=True, exhausted=True, items_seen=137, items_skipped=0, stored_total=137,
                provider_media_count=140, older_than_retention=0, permission_not_granted=0)
    return h.coverage_gaps(**{**base, **kw})


def test_coverage_gaps():
    assert gaps() == [{"code": "provider_count_mismatch", "count": 3}]
    assert gaps(stored_total=140) == [] and gaps(provider_media_count=None) == []
    assert gaps(exhausted=False) == [{"code": "not_exhausted", "count": None}]
    assert gaps(has_import=False, exhausted=False, items_seen=0) == [{"code": "never_imported", "count": None}]
    full = gaps(items_seen=10000, older_than_retention=40, permission_not_granted=5, items_skipped=2)
    assert [g["code"] for g in full] == ["provider_count_mismatch", "provider_limit_10k",
                                         "insights_older_than_retention", "insights_permission_not_granted",
                                         "items_skipped"]
    assert {g["code"] for g in full} | {"never_imported", "not_exhausted"} == set(h.GAP_CODES)


def test_parse_timestamp():
    assert h.parse_timestamp("2026-12-05T10:00:00+0000") == datetime(2026, 12, 5, 10, tzinfo=UTC)
    assert h.parse_timestamp("2026-12-05T10:00:00Z") == datetime(2026, 12, 5, 10, tzinfo=UTC)
    for bad in ("2026-12-05T10:00:00", "soon", "", None, 5):
        assert h.parse_timestamp(bad) is None


# --- live client ------------------------------------------------------------------------------------


class Fetch:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, url, params):
        self.calls.append((url, dict(params)))
        return self.answers.pop(0)


def live(fetch):
    return LiveMeta(app_id="1", app_secret="s", config_id="c", redirect_uri="https://x/cb",
                    graph_version="v27.0", fetch=fetch)


def test_live_paging_follows_after_uses_until_and_trusts_only_paging_next():
    fetch = Fetch([
        (200, {"data": [{"id": "m1"}, "junk"], "paging": {"cursors": {"after": "A1"}, "next": "https://n"}}),
        (200, {"data": [{"id": "m2"}], "paging": {"cursors": {"after": "A2"}}}),  # no next: last page
    ])
    meta = live(fetch)
    first = meta.list_media_page("tok", "17", limit=2, until=1700000000)
    assert first == MediaPage(items=[{"id": "m1"}], next_cursor="A1")
    second = meta.list_media_page("tok", "17", limit=2, after="A1", until=1700000000)
    assert second.next_cursor is None and second.items == [{"id": "m2"}]
    (url1, p1), (url2, p2) = fetch.calls
    assert url1 == url2 == "https://graph.facebook.com/v27.0/17/media"
    assert p1["until"] == "1700000000" and "after" not in p1 and p1["limit"] == "2"
    assert p1["fields"] == ("id,caption,media_type,media_product_type,permalink,timestamp,"
                            "like_count,comments_count")
    assert p2["after"] == "A1" and "until" not in p2  # inside a run the cursor wins
    empty = live(Fetch([(200, {"data": []})])).list_media_page("tok", "17", limit=5)
    assert empty == MediaPage(items=[], next_cursor=None)


def test_new_error_codes_and_no_live_retry_after():
    assert classify_error(400, {"error": {"code": 102}}).code == "meta_token_invalid"
    err = classify_error(400, {"error": {"code": 80001}})
    assert (err.code, err.retryable, err.retry_after_seconds) == ("meta_rate_limited", True, None)
    with pytest.raises(MetaError) as exc:
        live(Fetch([(400, {"error": {"code": 80002}})])).list_media_page("tok", "17", limit=5)
    assert exc.value.code == "meta_rate_limited" and exc.value.retry_after_seconds is None
