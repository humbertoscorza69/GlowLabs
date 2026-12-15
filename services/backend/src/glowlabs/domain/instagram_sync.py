"""The ``instagram_sync`` job kind: read one connected account's profile and
recent media. Read-only: it calls nothing that writes.

Result contract ``instagram_sync.v1``. Every number is either a value the API
returned or ``null`` with a reason in ``unavailable``; nothing is estimated
and a missing number is never a zero.
"""

from __future__ import annotations

from typing import Any

from glowlabs.integrations.meta.api import (
    INSIGHT_METRICS,
    PERMISSION_INSIGHTS,
    MetaApi,
    MetaError,
)

KIND = "instagram_sync"
SCHEMA_VERSION = "instagram_sync.v1"
STAGES = ("profile", "media", "insights")
MEDIA_LIMIT = 25
SOURCES = ("mock", "live")

PROFILE_TEXT = ("username", "name", "biography")
PROFILE_COUNTS = ("followers_count", "follows_count", "media_count")
MEDIA_TEXT = ("caption", "media_type", "media_product_type", "permalink", "timestamp")
MEDIA_COUNTS = ("like_count", "comments_count")
ALL_INSIGHTS = tuple(sorted({m for metrics in INSIGHT_METRICS.values() for m in metrics}))

UNAVAILABLE_REASONS = (
    "not_returned_by_api",  # asked for, and the answer did not contain it
    "permission_not_granted",  # the authorization does not include insights
    "not_supported_for_media_type",  # no insight metrics are asked for this type
    "request_failed",  # the insights call for this media failed
)


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _number(value: Any) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return value


def _text(value: Any, limit: int) -> str | None:
    return value[:limit] if isinstance(value, str) and value else None


def normalize_media(meta: MetaApi, token: str, raw: dict[str, Any], *,
                    insights_granted: bool) -> dict[str, Any] | None:
    """One media item as the ``instagram_sync.v1`` contract stores it, its
    insights included; ``None`` when it has no id. Shared by the quick sync
    and the historical import. Raises ``MetaError`` only when the token is no
    longer usable; any other failed insights call marks the metrics."""
    media_id = _text(str(raw.get("id") or ""), 200)
    if media_id is None:
        return None
    item: dict[str, Any] = {"ig_media_id": media_id, "metrics": {}, "unavailable": {}}
    for name in MEDIA_TEXT:
        item[name] = _text(raw.get(name), 2200)
    for name in MEDIA_COUNTS:
        item["metrics"][name] = _count(raw.get(name))
        if item["metrics"][name] is None:
            item["unavailable"][name] = "not_returned_by_api"

    wanted = INSIGHT_METRICS.get(item["media_product_type"] or "")
    values: dict[str, Any] = {}
    if wanted is None:
        reason = "not_supported_for_media_type"
    elif not insights_granted:
        reason = "permission_not_granted"
    else:
        reason = "not_returned_by_api"
        try:
            values = meta.media_insights(token, media_id, wanted)
        except MetaError as exc:
            # A refused token, a rate limit or any other failure worth a retry
            # ends the read: stored as ``request_failed`` it would never be
            # read again (an import's checkpoint moves past it).
            if exc.code == "meta_token_invalid" or exc.retryable:
                raise
            reason = "permission_not_granted" if exc.code == "meta_permission_missing" else "request_failed"
    for name in wanted or ALL_INSIGHTS:
        item["metrics"][name] = _number(values.get(name))
        if item["metrics"][name] is None:
            item["unavailable"][name] = reason
    return item


def item_problem(item: Any) -> str | None:
    """Check of one stored media item: every metric has a value or a reason,
    never both, never neither."""
    if not isinstance(item, dict) or not isinstance(item.get("ig_media_id"), str):
        return "invalid_result"
    if not 1 <= len(item["ig_media_id"]) <= 200:
        return "invalid_result"
    metrics, unavailable = item.get("metrics"), item.get("unavailable")
    if not isinstance(metrics, dict) or not isinstance(unavailable, dict):
        return "invalid_result"
    for name, value in metrics.items():
        if (value is None) != (name in unavailable):
            return "invalid_result"
        if value is not None and _number(value) is None:
            return "invalid_result"
    if any(reason not in UNAVAILABLE_REASONS for reason in unavailable.values()):
        return "invalid_result"
    for name in MEDIA_TEXT:
        if item.get(name) is not None and not isinstance(item[name], str):
            return "invalid_result"
    return None


def run_sync(*, meta: MetaApi, token: str, ig_user_id: str, scopes: list[str],
             limit: int = MEDIA_LIMIT) -> dict[str, Any]:
    """Raises ``MetaError`` when the profile or the media list cannot be read.
    A failed insights call for one media only marks that media's metrics."""
    raw_profile = meta.get_profile(token, ig_user_id)
    if str(raw_profile.get("id")) != ig_user_id:
        raise MetaError("meta_request_rejected")
    profile: dict[str, Any] = {"ig_user_id": ig_user_id, "unavailable": {}}
    for name in PROFILE_TEXT:
        profile[name] = _text(raw_profile.get(name), 2200)
    for name in PROFILE_COUNTS:
        profile[name] = _count(raw_profile.get(name))
    for name in PROFILE_TEXT + PROFILE_COUNTS:
        if profile[name] is None:
            profile["unavailable"][name] = "not_returned_by_api"

    insights_granted = PERMISSION_INSIGHTS in scopes
    media: list[dict[str, Any]] = []
    for raw in meta.list_media(token, ig_user_id, limit)[:limit]:
        item = normalize_media(meta, token, raw, insights_granted=insights_granted)
        if item is not None:
            media.append(item)

    return {
        "schema_version": SCHEMA_VERSION,
        "source": meta.name,
        "synthetic": meta.name == "mock",
        "read_only": True,
        "scopes": sorted(scopes),
        "insights_permission": insights_granted,
        "profile": profile,
        "media": media,
    }


def result_problem(result: Any, *, ig_user_id: str | None = None) -> str | None:
    """The worker's own check before anything is stored."""
    if not isinstance(result, dict) or result.get("schema_version") != SCHEMA_VERSION:
        return "unexpected_schema_version"
    if result.get("source") not in SOURCES or result.get("read_only") is not True:
        return "invalid_result"
    if result.get("synthetic") is not (result["source"] == "mock"):
        return "invalid_result"
    profile, media = result.get("profile"), result.get("media")
    if not isinstance(profile, dict) or not isinstance(media, list) or len(media) > MEDIA_LIMIT:
        return "invalid_result"
    if not isinstance(profile.get("ig_user_id"), str) or not isinstance(profile.get("unavailable"), dict):
        return "invalid_result"
    if ig_user_id is not None and profile["ig_user_id"] != ig_user_id:
        return "invalid_result"
    for name in PROFILE_COUNTS:
        if (profile.get(name) is None) != (name in profile["unavailable"]):
            return "invalid_result"
    seen: set[str] = set()
    for item in media:
        if item_problem(item):
            return "invalid_result"
        if item["ig_media_id"] in seen:
            return "invalid_result"
        seen.add(item["ig_media_id"])
    return None
