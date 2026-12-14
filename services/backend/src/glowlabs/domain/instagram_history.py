"""The ``instagram_history`` job kind: walk one connected account's media
from the newest to the oldest the API returns, page by page. Read-only.

The handler child streams one ``page`` message per page and then one
``result``; the worker stores every page as it arrives (docs/instagram.md).
Each media item is normalised by the same function as the quick sync, so the
rule "a metric is a value or ``null`` with a reason" is the same.

Resume rule: Meta documents that cursors must not be stored (they stop
working once media is added or deleted) and documents ``until`` on
``GET /{ig-user}/media``. Inside one attempt the cursor is followed; every new
attempt and every resumed run starts at ``until = oldest stored + 1 s`` with
no cursor, and deduplication on the media id absorbs the overlap.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from glowlabs.domain.instagram_sync import SOURCES, item_problem, normalize_media
from glowlabs.integrations.meta.api import PERMISSION_INSIGHTS, MetaApi, MetaError

KIND = "instagram_history"
SCHEMA_VERSION = "instagram_history.v1"
MAX_PAGE_SIZE = 100
CURSOR_MAX = 2000
# Meta returns at most the 10K most recent media of an account.
PROVIDER_LIMIT = 10000
# Meta keeps media insights for up to two years.
INSIGHTS_RETENTION_DAYS = 730
PAUSE_REASONS = ("item_limit", "attempts_exhausted")
GAP_CODES = (
    "never_imported", "not_exhausted", "provider_count_mismatch", "provider_limit_10k",
    "insights_older_than_retention", "insights_permission_not_granted", "items_skipped",
)


def parse_timestamp(value: Any) -> datetime | None:
    """A media ``timestamp`` as Meta writes it (``2026-12-05T10:00:00+0000``),
    timezone-aware; ``None`` when it cannot be read."""
    if not isinstance(value, str) or not value:
        return None
    for parse in (lambda v: datetime.strptime(v, "%Y-%m-%dT%H:%M:%S%z"), datetime.fromisoformat):
        try:
            parsed = parse(value)
        except ValueError:
            continue
        if parsed.tzinfo is not None:
            return parsed
    return None


def _count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def page_problem(page: Any, *, expected_index: int | None = None,
                 max_items: int | None = None) -> str | None:
    """The worker's check of one page before anything of it is stored."""
    if not isinstance(page, dict):
        return "invalid_result"
    index, items = page.get("index"), page.get("items")
    if not _count(index) or (expected_index is not None and index != expected_index):
        return "invalid_result"
    if not isinstance(items, list) or len(items) > MAX_PAGE_SIZE:
        return "invalid_result"
    skipped = page.get("skipped", 0)
    if not _count(skipped):
        return "invalid_result"
    if max_items is not None and len(items) + skipped > max_items:
        return "invalid_result"
    cursor, has_more = page.get("next_cursor"), page.get("has_more")
    if not isinstance(has_more, bool):
        return "invalid_result"
    if cursor is not None and not (isinstance(cursor, str) and 1 <= len(cursor) <= CURSOR_MAX):
        return "invalid_result"
    if has_more != (cursor is not None):
        return "invalid_result"
    count = page.get("provider_media_count")
    if count is not None and not _count(count):
        return "invalid_result"
    seen: set[str] = set()
    for item in items:
        if item_problem(item) or parse_timestamp(item.get("timestamp")) is None:
            return "invalid_result"
        if item["ig_media_id"] in seen:
            return "invalid_result"
        seen.add(item["ig_media_id"])
    return None


def result_problem(result: Any) -> str | None:
    if not isinstance(result, dict) or result.get("schema_version") != SCHEMA_VERSION:
        return "unexpected_schema_version"
    if result.get("source") not in SOURCES or result.get("read_only") is not True:
        return "invalid_result"
    if result.get("synthetic") is not (result["source"] == "mock"):
        return "invalid_result"
    exhausted, pause = result.get("exhausted"), result.get("pause_reason")
    if not isinstance(exhausted, bool) or pause not in (None, "item_limit"):
        return "invalid_result"
    if exhausted == (pause is not None):
        return "invalid_result"  # exactly one: exhausted, or paused at the item limit
    if not _count(result.get("pages")) or not _count(result.get("items")):
        return "invalid_result"
    return None


def coverage_gaps(*, has_import: bool, exhausted: bool, items_seen: int, items_skipped: int,
                  stored_total: int, provider_media_count: int | None, older_than_retention: int,
                  permission_not_granted: int) -> list[dict[str, Any]]:
    """Why the stored media may not be the account's whole history, one entry
    per reason, in a fixed order. ``count`` is ``None`` where no number
    applies."""
    gaps: list[dict[str, Any]] = []
    if not has_import:
        gaps.append({"code": "never_imported", "count": None})
    elif not exhausted:
        gaps.append({"code": "not_exhausted", "count": None})
    if (has_import and exhausted and provider_media_count is not None
            and stored_total < provider_media_count):
        gaps.append({"code": "provider_count_mismatch", "count": provider_media_count - stored_total})
    if items_seen >= PROVIDER_LIMIT:
        gaps.append({"code": "provider_limit_10k", "count": None})
    if older_than_retention > 0:
        gaps.append({"code": "insights_older_than_retention", "count": older_than_retention})
    if permission_not_granted > 0:
        gaps.append({"code": "insights_permission_not_granted", "count": permission_not_granted})
    if items_skipped > 0:
        gaps.append({"code": "items_skipped", "count": items_skipped})
    return gaps


def run_history(meta: MetaApi, token: str, ig_user_id: str, scopes: list[str], until: int | None,
                page_size: int, remaining: int,
                emit_page: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """Read pages until the provider has no more or ``remaining`` media were
    read. ``until`` (Unix seconds) is where this attempt starts; ``None``
    means the newest media. Raises ``MetaError`` when a call fails: every page
    already emitted stays stored."""
    profile = meta.get_profile(token, ig_user_id)
    if str(profile.get("id")) != ig_user_id:
        raise MetaError("meta_request_rejected")
    provider_count = profile.get("media_count") if _count(profile.get("media_count")) else None
    insights_granted = PERMISSION_INSIGHTS in scopes
    page_size = max(1, min(MAX_PAGE_SIZE, page_size))
    cursor: str | None = None
    index = items_total = 0
    exhausted = False
    while remaining > 0:
        limit = min(page_size, remaining)
        page = meta.list_media_page(token, ig_user_id, limit=limit, after=cursor,
                                    until=None if cursor else until)
        raw_items = page.items[:limit]
        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        skipped = 0
        for raw in raw_items:
            item = normalize_media(meta, token, raw, insights_granted=insights_granted)
            if item is None or parse_timestamp(item.get("timestamp")) is None or item["ig_media_id"] in seen:
                skipped += 1
                continue
            seen.add(item["ig_media_id"])
            items.append(item)
        # An empty page ends the walk, whatever the cursor says: following it
        # could loop without reading anything.
        cursor = page.next_cursor if raw_items else None
        emit_page({"index": index, "items": items, "has_more": cursor is not None,
                   "next_cursor": cursor, "provider_media_count": provider_count, "skipped": skipped})
        index += 1
        items_total += len(items)
        remaining -= len(raw_items)
        if cursor is None:
            exhausted = True
            break
    return {
        "schema_version": SCHEMA_VERSION,
        "source": meta.name,
        "synthetic": meta.name == "mock",
        "read_only": True,
        "exhausted": exhausted,
        "pause_reason": None if exhausted else "item_limit",
        "pages": index,
        "items": items_total,
    }
