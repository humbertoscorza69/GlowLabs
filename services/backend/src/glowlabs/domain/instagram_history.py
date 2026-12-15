"""The ``instagram_history`` job kind: walk one connected account's media
from the newest to the oldest the API returns, page by page. Read-only.

The handler child streams one ``page`` message per page and then one
``result``; the worker stores every page as it arrives (docs/instagram.md).
Each media item is normalised by the same function as the quick sync, so the
rule "a metric is a value or ``null`` with a reason" is the same.

Resume rule: Meta documents that cursors must not be stored (they stop
working once media is added or deleted) and documents ``until`` on
``GET /{ig-user}/media``. Inside one attempt the cursor is followed; every new
attempt and every resumed run starts at ``until = checkpoint + 1 s`` with no
cursor. The checkpoint is the oldest timestamp read so far (stored or
skipped). The second at the checkpoint is therefore read again: the media of
it already stored (``known_ids``) and the skipped items of it already counted
(``boundary_skipped``) are passed over, neither stored, counted nor charged to
the run's limit, so every run with a limit of at least one either reads
something new or reaches the end.

Nothing a provider returns is dropped: a page larger than asked for is read
whole (in chunks of at most ``MAX_PAGE_SIZE`` items per emitted page); when
the run's limit ends inside a page the walk stops there, and the next run
starts at that page's checkpoint again.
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
    checkpoint = page.get("checkpoint")
    if checkpoint is not None:
        if not isinstance(checkpoint, dict) or parse_timestamp(checkpoint.get("at")) is None:
            return "invalid_result"
        if not _count(checkpoint.get("skipped")) or checkpoint["skipped"] > skipped:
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


def _second(moment: datetime | None) -> int | None:
    return None if moment is None else int(moment.timestamp())


def _checkpoint(entries: list[tuple[dict[str, Any] | None, datetime | None]]) -> dict[str, Any] | None:
    """The oldest timestamp among ``entries`` and how many skipped ones are at
    that second; ``None`` when no entry has a timestamp."""
    times = [moment for _, moment in entries if moment is not None]
    if not times:
        return None
    oldest = min(times)
    skipped = sum(1 for item, moment in entries if item is None and _second(moment) == _second(oldest))
    return {"at": oldest.isoformat(), "skipped": skipped}


def run_history(meta: MetaApi, token: str, ig_user_id: str, scopes: list[str], until: int | None,
                page_size: int, remaining: int, emit_page: Callable[[dict[str, Any]], None], *,
                known_ids: list[str] | tuple[str, ...] = (), boundary_skipped: int = 0) -> dict[str, Any]:
    """Read pages until the provider has no more or ``remaining`` media were
    read. ``until`` (Unix seconds) is where this attempt starts; ``None``
    means the newest media. ``known_ids`` and ``boundary_skipped`` describe
    the second just before ``until`` as earlier runs left it. Raises
    ``MetaError`` when a call fails: every page already emitted stays
    stored."""
    profile = meta.get_profile(token, ig_user_id)
    if str(profile.get("id")) != ig_user_id:
        raise MetaError("meta_request_rejected")
    provider_count = profile.get("media_count") if _count(profile.get("media_count")) else None
    insights_granted = PERMISSION_INSIGHTS in scopes
    page_size = max(1, min(MAX_PAGE_SIZE, page_size))
    known = set(known_ids)
    boundary = None if until is None else until - 1
    ignore_skipped = max(0, boundary_skipped) if boundary is not None else 0
    seen_known: set[str] = set()
    cursor: str | None = None
    index = items_total = 0
    budget = remaining
    exhausted = False

    def emit(entries: list[tuple[dict[str, Any] | None, datetime | None]], has_more: bool) -> None:
        nonlocal index
        items = [item for item, _ in entries if item is not None]
        emit_page({"index": index, "items": items, "has_more": has_more,
                   "next_cursor": cursor if has_more else None, "provider_media_count": provider_count,
                   "skipped": len(entries) - len(items), "checkpoint": _checkpoint(entries)})
        index += 1

    while budget > 0:
        # Ask for room for what will be passed over as well.
        ignorable = len(known - seen_known) + ignore_skipped
        limit = max(1, min(page_size, budget + ignorable))
        page = meta.list_media_page(token, ig_user_id, limit=limit, after=cursor,
                                    until=None if cursor else until)
        raw_items = list(page.items)
        entries: list[tuple[dict[str, Any] | None, datetime | None]] = []
        ids: set[str] = set()
        cut = False
        for raw in raw_items:
            raw_id = str(raw.get("id") or "") if isinstance(raw, dict) else ""
            if raw_id and raw_id in known:
                seen_known.add(raw_id)
                continue
            if budget == 0:
                cut = True  # the rest is read again by the next run, from the checkpoint
                break
            moment = parse_timestamp(raw.get("timestamp")) if isinstance(raw, dict) else None
            item = None
            if isinstance(raw, dict) and moment is not None and raw_id not in ids:
                item = normalize_media(meta, token, raw, insights_granted=insights_granted)
            if item is None and boundary is not None and _second(moment) == boundary and ignore_skipped:
                ignore_skipped -= 1  # counted by an earlier run
                continue
            if item is not None:
                ids.add(item["ig_media_id"])
            entries.append((item, moment))
            budget -= 1
        # An empty page ends the walk, whatever the cursor says: following it
        # could loop without reading anything.
        cursor = page.next_cursor if raw_items and not cut else None
        has_more = cursor is not None
        chunks = [entries[i:i + MAX_PAGE_SIZE] for i in range(0, len(entries), MAX_PAGE_SIZE)] or [[]]
        for chunk in chunks:
            emit(chunk, has_more)
            items_total += sum(1 for item, _ in chunk if item is not None)
        if cut:
            break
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
