"""Stand-in for Meta, for tests and demos. Deterministic, offline, synthetic.

It answers like the live boundary would, from fixed invented data. The
authorization "page" is one of GlowLabs' own (``/api/v1/meta/mock/dialog``),
clearly labelled; it never looks like Meta's. Codes and tokens are plain
strings that select a scenario; none is a credential.

Scenarios, chosen by the code the mock consent page hands back:

* ``mock-code-ok``: one account, both permissions;
* ``mock-code-basic``: one account, no insights permission;
* ``mock-code-two``: two accounts assigned (the member must choose one);
* ``mock-code-none``: consent given but no account assigned;
* ``mock-code-revoked``: connects, then every read answers "token invalid";
* ``mock-code-history``: one account with 137 media (its profile says 140);
* ``mock-code-history-rate``: as ``history``, but the third page of the
  first attempt answers "rate limited" (minimum wait 1 s);
* ``mock-code-history-revoked``: as ``history``, but from the third page on
  every call answers "token invalid";
* ``mock-code-history-slow``: as ``history``, one second per page;
* ``mock-code-history-insights-rate``: as ``history``, but on the second page
  of the first attempt an insights call answers "rate limited";
* ``mock-code-history-ties``: one account with 23 media built to test resume
  at date boundaries (several media in one second across a page boundary,
  more media in one second than a small page, midnight UTC written with and
  without an offset, one item without an id);
* anything else: the exchange is rejected.
"""

from __future__ import annotations

import time
import urllib.parse
from datetime import UTC, datetime, timedelta
from typing import Any

from glowlabs.integrations.meta.api import (
    PERMISSION_BASIC,
    PERMISSION_INSIGHTS,
    MediaPage,
    MetaError,
    TokenGrant,
)

SCENARIOS = ("ok", "basic", "two", "none", "revoked",
             "history", "history-rate", "history-revoked", "history-slow", "history-insights-rate",
             "history-ties")
# What the mock consent page offers, one line per scenario.
LABELS = {
    "ok": "Allow (one account, profile, media and insights)",
    "basic": "Allow without insights",
    "two": "Allow two accounts",
    "none": "Allow, but no Instagram account is assigned",
    "revoked": "Allow, then behave as if access was removed afterwards",
    "history": "Allow an account with a long history (137 media)",
    "history-rate": "Allow the long history, with one rate-limited page",
    "history-revoked": "Allow the long history, then remove access during the import",
    "history-slow": "Allow the long history, one second per page",
    "history-insights-rate": "Allow the long history, with one rate-limited insights call",
    "history-ties": "Allow an account whose media share timestamps (23 media)",
}
HISTORY_ACCOUNT = {"id": "17840000000000003", "username": "cafe.lumen.archive"}
ACCOUNTS = {
    "ok": [{"id": "17840000000000001", "username": "cafe.lumen.demo"}],
    "basic": [{"id": "17840000000000001", "username": "cafe.lumen.demo"}],
    "revoked": [{"id": "17840000000000001", "username": "cafe.lumen.demo"}],
    "two": [{"id": "17840000000000001", "username": "cafe.lumen.demo"},
            {"id": "17840000000000002", "username": "cafe.lumen.eventos"}],
    "none": [],
    **{name: [HISTORY_ACCOUNT] for name in SCENARIOS if name.startswith("history")},
}
PROFILE = {
    "name": "Café Lumen (invented account)", "biography": "Synthetic profile for the GlowLabs demo.",
    "followers_count": 1840, "follows_count": 312, "media_count": 3,
}
# The third item returns no like count and no insights, as the API does for
# some media: the sync must show them as unavailable, not as zero.
MEDIA = [
    {"id": "18000000000000001", "caption": "Saturday tasting (synthetic)", "media_type": "VIDEO",
     "media_product_type": "REELS", "permalink": "https://www.instagram.com/reel/SYNTHETIC1/",
     "timestamp": "2026-12-05T10:00:00+0000", "like_count": 212, "comments_count": 18},
    {"id": "18000000000000002", "caption": "New beans (synthetic)", "media_type": "IMAGE",
     "media_product_type": "FEED", "permalink": "https://www.instagram.com/p/SYNTHETIC2/",
     "timestamp": "2026-12-02T09:30:00+0000", "like_count": 97, "comments_count": 4},
    {"id": "18000000000000003", "media_type": "CAROUSEL_ALBUM", "media_product_type": "FEED",
     "permalink": "https://www.instagram.com/p/SYNTHETIC3/",
     "timestamp": "2026-11-28T17:45:00+0000", "comments_count": 2},
]
INSIGHTS = {
    "18000000000000001": {"reach": 5400, "views": 7300, "saved": 61, "shares": 40,
                          "total_interactions": 331, "ig_reels_avg_watch_time": 6200},
    # ``views`` is not returned for this one.
    "18000000000000002": {"reach": 1900, "saved": 12, "shares": 3, "total_interactions": 116},
}

# The long-history account: 137 invented media, one every eight days from
# 2026-12-10 back to 2023-12, REELS / FEED image / FEED carousel in turn.
# Every tenth has no like count, and media older than the cutoff (two years
# before the newest) return no insights, as Meta keeps them for two years.
HISTORY_TOTAL = 137
HISTORY_PROFILE = {**PROFILE, "name": "Café Lumen archive (invented account)", "media_count": 140}
HISTORY_NEWEST = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
HISTORY_INSIGHTS_CUTOFF = datetime(2024, 12, 10, tzinfo=UTC)
_HISTORY_KINDS = (("VIDEO", "REELS"), ("IMAGE", "FEED"), ("CAROUSEL_ALBUM", "FEED"))


def _history_item(n: int) -> dict[str, Any]:
    media_type, product = _HISTORY_KINDS[n % 3]
    item: dict[str, Any] = {
        "id": f"1810000000{n + 1:07d}", "caption": f"Archive post {HISTORY_TOTAL - n} (synthetic)",
        "media_type": media_type, "media_product_type": product,
        "permalink": f"https://www.instagram.com/p/SYNTHH{n + 1:03d}/",
        "timestamp": (HISTORY_NEWEST - timedelta(days=8 * n)).strftime("%Y-%m-%dT%H:%M:%S+0000"),
        "comments_count": n % 7,
    }
    if n % 10 != 4:
        item["like_count"] = 40 + (n * 13) % 300
    return item


def _history_insights(n: int) -> dict[str, Any]:
    if HISTORY_NEWEST - timedelta(days=8 * n) < HISTORY_INSIGHTS_CUTOFF:
        return {}
    values = {"reach": 500 + 11 * n, "views": 800 + 17 * n, "saved": n % 23, "shares": n % 11,
              "total_interactions": 60 + n}
    if n % 3 == 0:
        values["ig_reels_avg_watch_time"] = 3000 + 10 * n
    return values


HISTORY_MEDIA = [_history_item(n) for n in range(HISTORY_TOTAL)]
HISTORY_INSIGHTS = {_history_item(n)["id"]: _history_insights(n) for n in range(HISTORY_TOTAL)}

# The ties account, newest first, in Meta's order. With pages of 5: page 1
# ends inside the midnight group; the 23:59:59 group is longer than a page.
_TIES = (
    [("2026-12-10T12:00:00+0000", 3)]
    # Midnight UTC, twice written plainly and twice with an offset (same instant).
    + [("2026-12-10T00:00:00+0000", 1), ("2026-12-10T01:00:00+0100", 1),
       ("2026-12-10T00:00:00+0000", 1), ("2026-12-09T21:00:00-0300", 1)]
    + [("2026-12-09T23:59:59+0000", 7)]
    + [(f"2026-12-08T10:00:0{n}+0000", 1) for n in range(4, -1, -1)]
    + [("2026-12-01T00:00:00+0000", 3), ("2026-11-30T23:59:59+0000", 1)]
)
TIES_MEDIA: list[dict[str, Any]] = []
for _stamp, _repeat in _TIES:
    for _ in range(_repeat):
        _n = len(TIES_MEDIA)
        TIES_MEDIA.append({"id": f"1820000000{_n + 1:07d}", "caption": f"Tie {_n} (synthetic)",
                           "media_type": "IMAGE", "media_product_type": "FEED",
                           "permalink": f"https://www.instagram.com/p/SYNTHT{_n + 1:03d}/",
                           "timestamp": _stamp, "like_count": 10 + _n, "comments_count": 0})
# The middle one of the three at 2026-12-01 midnight has no id: never stored.
del TIES_MEDIA[20]["id"]
TIES_PROFILE = {**HISTORY_PROFILE, "name": "Ties (invented account)", "media_count": len(TIES_MEDIA)}


def _epoch(item: dict[str, Any]) -> int:
    return int(datetime.strptime(item["timestamp"], "%Y-%m-%dT%H:%M:%S%z").timestamp())


def _scenario(token: str) -> str:
    name = token.removeprefix("mock-token-")
    if not token.startswith("mock-token-") or name not in SCENARIOS:
        raise MetaError("meta_token_invalid", meta_code=190)
    return name


class MockMeta:
    name = "mock"

    def __init__(self, *, dialog_url: str, redirect_uri: str, attempt: int = 1) -> None:
        self._dialog_url, self._redirect_uri = dialog_url, redirect_uri
        # Which attempt of a job this instance serves, and how many media
        # pages it answered: the history scenarios misbehave on a given page.
        self._attempt = attempt
        self._pages = 0
        self._revoked = False

    def authorization_url(self, *, state: str) -> str:
        return self._dialog_url + "?" + urllib.parse.urlencode({"state": state})

    def exchange_code(self, code: str) -> TokenGrant:
        name = code.removeprefix("mock-code-")
        if not code.startswith("mock-code-") or name not in SCENARIOS:
            raise MetaError("meta_request_rejected", meta_code=100)
        scopes = (PERMISSION_BASIC,) if name == "basic" else (PERMISSION_BASIC, PERMISSION_INSIGHTS)
        return TokenGrant(access_token=f"mock-token-{name}", expires_at=None, expiry_known=True,
                          scopes=scopes, client_business_id="mock-business-1")

    def list_accounts(self, token: str) -> list[dict[str, str]]:
        return [dict(row) for row in ACCOUNTS[_scenario(token)]]

    def _readable(self, token: str) -> str:
        name = _scenario(token)
        if name == "revoked" or self._revoked:
            raise MetaError("meta_token_invalid", meta_code=190, meta_subcode=467)
        return name

    def get_profile(self, token: str, ig_user_id: str) -> dict[str, Any]:
        name = self._readable(token)
        account = next((a for a in ACCOUNTS[name] if a["id"] == ig_user_id), None)
        if account is None:
            raise MetaError("meta_permission_missing", meta_code=10)
        if name == "history-ties":
            return {**account, **TIES_PROFILE}
        return {**account, **(HISTORY_PROFILE if name.startswith("history") else PROFILE)}

    def list_media(self, token: str, ig_user_id: str, limit: int) -> list[dict[str, Any]]:
        name = _scenario(token)
        self.get_profile(token, ig_user_id)
        source = HISTORY_MEDIA if name.startswith("history") else MEDIA
        return [dict(row) for row in source[:limit]]

    def list_media_page(self, token: str, ig_user_id: str, *, limit: int, after: str | None = None,
                        until: int | None = None) -> MediaPage:
        name = _scenario(token)
        self.get_profile(token, ig_user_id)
        self._pages += 1
        if name == "history-revoked" and self._pages >= 3:
            self._revoked = True
            raise MetaError("meta_token_invalid", meta_code=190, meta_subcode=460)
        if name == "history-rate" and self._attempt == 1 and self._pages == 3:
            raise MetaError("meta_rate_limited", retryable=True, meta_code=4, retry_after_seconds=1)
        if name == "history-slow":
            time.sleep(1)
        # The cursor names the filter it belongs to and the next position;
        # it is opaque to the caller, as Meta's is.
        if after:
            try:
                prefix, bound, offset = after.split(".")
                if prefix != "mock-c":
                    raise ValueError(after)
                until, start = (int(bound) or None), int(offset)
            except ValueError:
                raise MetaError("meta_request_rejected", meta_code=100) from None
        else:
            start = 0
        source = (TIES_MEDIA if name == "history-ties" else
                  HISTORY_MEDIA if name.startswith("history") else MEDIA)
        rows = [row for row in source if until is None or _epoch(row) < until]
        page = rows[start:start + max(1, limit)]
        end = start + len(page)
        cursor = f"mock-c.{until or 0}.{end}" if end < len(rows) else None
        return MediaPage(items=[dict(row) for row in page], next_cursor=cursor)

    def media_insights(self, token: str, media_id: str, metrics: tuple[str, ...]) -> dict[str, Any]:
        name = self._readable(token)
        if name == "basic":
            raise MetaError("meta_permission_missing", meta_code=10)
        if name == "history-insights-rate" and self._attempt == 1 and self._pages == 2:
            raise MetaError("meta_rate_limited", retryable=True, meta_code=4, retry_after_seconds=1)
        if name == "history-ties":
            return {}
        known = INSIGHTS.get(media_id)
        if known is None:
            known = HISTORY_INSIGHTS.get(media_id)
        if known is None:
            raise MetaError("meta_request_rejected", meta_code=100)
        return {name: known[name] for name in metrics if name in known}


def get_meta(settings: Any):
    """The boundary this installation is configured for, or None."""
    if settings.meta_mode == "mock":
        return MockMeta(dialog_url=settings.web_base_url + "/api/v1/meta/mock/dialog",
                        redirect_uri=settings.meta_callback_url)
    if settings.meta_mode == "live":
        from glowlabs.integrations.meta.api import LiveMeta

        return LiveMeta(app_id=settings.meta_app_id, app_secret=settings.meta_app_secret,
                        config_id=settings.meta_config_id, redirect_uri=settings.meta_redirect_uri,
                        graph_version=settings.meta_graph_version)
    return None
