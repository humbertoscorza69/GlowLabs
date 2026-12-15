"""Resume of the historical import at date boundaries. The checkpoint is a
time (Meta forbids storing cursors), so media sharing one second are read
again on every resume. Against the mock's ``history-ties`` account (23 media,
pages of 5) and a real worker: nothing lost, nothing stored or counted twice,
correct coverage gaps, and every walk ends."""

from datetime import UTC, datetime

import pytest

from conftest import ApiClient, handler_command, scalar
from glowlabs.api.app import create_app
from glowlabs.domain import instagram_history as h
from glowlabs.integrations.meta.api import MediaPage
from glowlabs.integrations.meta.mock import HISTORY_ACCOUNT, HISTORY_MEDIA, TIES_MEDIA
from glowlabs.worker.main import Worker
from test_instagram_connection_api import connect, count
from test_instagram_history import drain, history, media_ids, start_import

STORED = [m["id"] for m in TIES_MEDIA if "id" in m]
MIDNIGHT = datetime(2026, 12, 10, tzinfo=UTC)
MAX_RUNS = 40


@pytest.fixture
def ties(meta_settings, app_engine, ids):
    settings = meta_settings.model_copy(update={"instagram_import_page_size": 5})
    client = ApiClient(create_app(settings, app_engine), "owner@aurora.test")
    connect(client, ids, settings, code="mock-code-history-ties")
    return client, settings


def resume_until_done(client, ids, settings, worker_engine, max_items):
    """Resume with a small limit until the import completes; the runs it took."""
    for runs in range(1, MAX_RUNS + 1):
        current = drain(client, ids, settings, worker_engine)
        if current["status"] == "completed":
            return runs
        assert current["status"] == "paused" and current["pause_reason"] == "item_limit"
        start_import(client, ids, max_items=max_items)
    raise AssertionError("the import did not finish: it is not making progress")


def assert_whole_and_exact(client, ids, owner_engine):
    stored = media_ids(owner_engine)
    assert sorted(stored) == sorted(STORED) and len(stored) == len(set(stored)) == 22
    done = history(client, ids)
    current = done["import"]
    assert (current["status"], current["exhausted"]) == ("completed", True)
    # Counted once each, whatever was read again at the boundaries.
    assert (current["items_new"], current["items_updated"], current["items_seen"], current["items_skipped"]) == (
        22, 0, 22, 1)
    gaps = {g["code"]: g["count"] for g in done["coverage"]["gaps"]}
    assert gaps == {"provider_count_mismatch": 1, "items_skipped": 1}
    assert done["coverage"]["stored_total"] == 22 and done["coverage"]["provider_media_count"] == 23


def test_interrupted_exactly_at_a_page_boundary_inside_one_second(ties, ids, owner_engine, worker_engine):
    """(a) Page 1 ends inside the midnight group; the attempt dies right after it."""
    client, settings = ties
    start_import(client, ids)
    crashing = Worker(settings, worker_engine, handler_command=handler_command("history_crash_handler.py", 1))
    assert crashing.run_once()
    waiting = history(client, ids)["import"]
    assert (waiting["status"], waiting["pages_done"]) == ("waiting", 1)
    assert media_ids(owner_engine) == STORED[:5]
    assert scalar(owner_engine, "SELECT checkpoint_at FROM instagram_imports") == MIDNIGHT
    drain(client, ids, settings, worker_engine)
    assert_whole_and_exact(client, ids, owner_engine)


def test_more_media_in_one_second_than_a_page_with_a_tiny_limit(ties, ids, owner_engine, worker_engine):
    """(b) Seven media at 23:59:59 with pages of five; paused inside them,
    then resumed one item at a time. Before the fix every resume re-read
    the stored ones at that second, charged them to the limit and paused
    again without progress."""
    client, settings = ties
    start_import(client, ids, max_items=9)
    paused = drain(client, ids, settings, worker_engine)
    assert (paused["status"], paused["run_items"]) == ("paused", 9)
    assert media_ids(owner_engine) == STORED[:9]
    start_import(client, ids, max_items=1)
    runs = resume_until_done(client, ids, settings, worker_engine, max_items=1)
    assert runs <= 15  # one new item per run, plus the item without an id
    assert_whole_and_exact(client, ids, owner_engine)


def test_interrupted_at_midnight_utc_with_offset_timestamps(ties, ids, owner_engine, worker_engine):
    """(c) Paused right after the first midnight media; the same instant is
    written as +0000, +0100 and -0300 by the others."""
    client, settings = ties
    start_import(client, ids, max_items=4)
    drain(client, ids, settings, worker_engine)
    assert scalar(owner_engine, "SELECT checkpoint_at FROM instagram_imports") == MIDNIGHT
    assert scalar(owner_engine, "SELECT oldest_posted_at FROM instagram_imports") == MIDNIGHT
    start_import(client, ids)
    drain(client, ids, settings, worker_engine)
    assert_whole_and_exact(client, ids, owner_engine)
    at_midnight = scalar(owner_engine, "SELECT count(*) FROM instagram_media WHERE posted_at = :t", t=MIDNIGHT)
    assert at_midnight == 4


def test_paused_exactly_at_a_page_boundary_then_resumed_in_small_steps(ties, ids, owner_engine, worker_engine):
    """(d) The item limit ends exactly with page 1, inside a second; then
    resumes of two items, also across the second without an id."""
    client, settings = ties
    start_import(client, ids, max_items=5)
    paused = drain(client, ids, settings, worker_engine)
    assert (paused["pages_done"], paused["run_items"]) == (1, 5)
    start_import(client, ids, max_items=2)
    assert resume_until_done(client, ids, settings, worker_engine, max_items=2) <= 12
    assert_whole_and_exact(client, ids, owner_engine)
    assert scalar(owner_engine, "SELECT checkpoint_skipped FROM instagram_imports") == 0


def test_the_137_media_account_with_a_limit_of_one(malice, ids, meta_settings, owner_engine, worker_engine):
    """Review finding 7, as stated: max_items=1, resume repeatedly."""
    connect(malice, ids, meta_settings, code="mock-code-history")
    start_import(malice, ids, max_items=1)
    for _ in range(5):
        drain(malice, ids, meta_settings, worker_engine)
        start_import(malice, ids, max_items=1)
    drain(malice, ids, meta_settings, worker_engine)
    assert count(owner_engine, "instagram_media") == 6
    start_import(malice, ids)
    done = drain(malice, ids, meta_settings, worker_engine)
    assert (done["status"], done["items_new"], done["items_seen"], done["items_updated"]) == (
        "completed", 137, 137, 0)


def test_a_rate_limited_insights_call_is_read_again(malice, ids, meta_settings, owner_engine, worker_engine):
    """Review finding 3: the insights call on page 2 is rate limited. It used
    to become ``request_failed`` and the page was stored without metrics."""
    connect(malice, ids, meta_settings, code="mock-code-history-insights-rate")
    start_import(malice, ids)
    worker = Worker(meta_settings, worker_engine)
    assert worker.run_once()
    waiting = history(malice, ids)["import"]
    assert (waiting["status"], waiting["error_code"], waiting["rate_limit_hits"]) == (
        "waiting", "meta_rate_limited", 1)
    assert count(owner_engine, "instagram_media") == 25
    done = drain(malice, ids, meta_settings, worker_engine, worker=worker)
    assert (done["status"], done["items_new"]) == ("completed", 137)
    assert scalar(owner_engine, "SELECT count(*) FROM instagram_media"
                  " WHERE unavailable::text LIKE '%request_failed%'") == 0


# --- the paging loop alone --------------------------------------------------------------------------


class Scripted:
    """A boundary that answers fixed pages."""

    name = "mock"

    def __init__(self, pages):
        self.pages, self.calls = list(pages), []

    def get_profile(self, token, ig_user_id):
        return {"id": ig_user_id, "media_count": 500}

    def list_media_page(self, token, ig_user_id, *, limit, after=None, until=None):
        self.calls.append({"limit": limit, "after": after, "until": until})
        return self.pages.pop(0)

    def media_insights(self, token, media_id, metrics):
        return {}


def _items(n, stamp="2026-12-01T00:00:00+0000", prefix="m"):
    return [dict(HISTORY_MEDIA[0], id=f"{prefix}{i}", timestamp=stamp) for i in range(n)]


def _walk(meta, **kw):
    pages: list[dict] = []
    defaults = {"until": None, "page_size": 25, "remaining": 2000}
    defaults.update(kw)
    result = h.run_history(meta, "t", HISTORY_ACCOUNT["id"], [], defaults.pop("until"), defaults.pop("page_size"),
                           defaults.pop("remaining"), pages.append, **defaults)
    return result, pages


def test_a_page_larger_than_asked_is_read_whole_in_chunks():
    """Review finding 9: items beyond ``limit`` were cut while the cursor moved on."""
    result, pages = _walk(Scripted([MediaPage(items=_items(130), next_cursor=None)]))
    assert [len(p["items"]) for p in pages] == [100, 30] and result["items"] == 130 and result["exhausted"]
    for index, page in enumerate(pages):
        assert h.page_problem(page, expected_index=index) is None


def test_the_limit_ends_inside_a_page_and_the_walk_stops_there():
    meta = Scripted([MediaPage(items=_items(25), next_cursor="c1")])
    result, pages = _walk(meta, remaining=10)
    assert [len(p["items"]) for p in pages] == [10] and result["pause_reason"] == "item_limit"
    assert pages[0]["next_cursor"] is None and len(meta.calls) == 1


def test_known_media_and_counted_skips_at_the_boundary_are_passed_over():
    boundary = int(datetime(2026, 12, 1, tzinfo=UTC).timestamp())
    page = _items(3) + [{"caption": "no id", "timestamp": "2026-12-01T00:00:00+0000"}] + _items(
        2, stamp="2026-11-30T00:00:00+0000", prefix="old")
    meta = Scripted([MediaPage(items=page, next_cursor=None)])
    result, pages = _walk(meta, until=boundary + 1, remaining=2, known_ids=["m0", "m1", "m2"],
                          boundary_skipped=1)
    assert meta.calls[0]["limit"] == 6  # room for what is passed over
    assert [i["ig_media_id"] for i in pages[0]["items"]] == ["old0", "old1"] and pages[0]["skipped"] == 0
    assert pages[0]["checkpoint"]["at"].startswith("2026-11-30") and result["exhausted"]
