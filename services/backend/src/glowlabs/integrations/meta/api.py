"""Meta boundary for the read-only Instagram connection.

One interface, two implementations: ``LiveMeta`` (Meta's Unified Login and the
Graph API, read calls only) and ``MockMeta`` (``mock.py``, nothing leaves the
machine). Everything else in GlowLabs talks to the interface.

Live flow, from Meta's documentation as read on 2026-12-14 (addresses in
docs/instagram.md). **Not yet run against Meta**: the app has no compatible
login configuration and no HTTPS callback yet.

* authorize: ``https://www.facebook.com/dialog/oauth`` with ``client_id``,
  ``config_id``, ``redirect_uri``, ``response_type=code`` and ``state``. No
  ``scope``: the login configuration carries the permissions;
* code exchange: ``GET /oauth/access_token`` with the app id and secret. The
  result is a business-integration system-user token of the client's
  business portfolio, used on ``graph.facebook.com``;
* accounts: ``GET /me/assigned_instagram_accounts``;
* reads: ``GET /{ig-user}``, ``GET /{ig-user}/media``, ``GET
  /{ig-media}/insights``.

This module contains no call that writes, publishes, messages or touches ads.
Shape guided by OpenReply 553bd17 (``lib/meta/oauth.ts``, ``lib/meta/
client.ts``); reference only, no code copied.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

DIALOG_URL = "https://www.facebook.com/dialog/oauth"
GRAPH_HOST = "https://graph.facebook.com"
TIMEOUT_SECONDS = 20

PROFILE_FIELDS = (
    "id", "username", "name", "biography", "profile_picture_url",
    "followers_count", "follows_count", "media_count",
)
MEDIA_FIELDS = (
    "id", "caption", "media_type", "media_product_type", "permalink", "timestamp",
    "like_count", "comments_count",
)
# Insight metrics asked for, by media product type. A metric the API does not
# return for a given media is recorded as unavailable, never as zero.
INSIGHT_METRICS = {
    "FEED": ("reach", "views", "saved", "shares", "total_interactions"),
    "REELS": ("reach", "views", "saved", "shares", "total_interactions", "ig_reels_avg_watch_time"),
}
PERMISSION_BASIC = "instagram_basic"
PERMISSION_INSIGHTS = "instagram_manage_insights"


class MetaError(Exception):
    """A failed call. ``code`` is GlowLabs' own stable name for the failure."""

    def __init__(self, code: str, *, retryable: bool = False, meta_code: int | None = None,
                 meta_subcode: int | None = None, retry_after_seconds: float | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.meta_code = meta_code
        self.meta_subcode = meta_subcode
        # The minimum wait the provider asked for, when it said. The live
        # client does not read Meta's rate-limit headers yet, so it is always
        # None there (documented gap); the mock sets it.
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True)
class TokenGrant:
    access_token: str
    # Seconds since the epoch, or None when the token does not expire or Meta
    # did not say. ``expiry_known`` tells the two apart.
    expires_at: int | None
    expiry_known: bool
    scopes: tuple[str, ...]
    client_business_id: str | None


@dataclass(frozen=True)
class MediaPage:
    """One page of ``GET /{ig-user}/media``, newest first. ``next_cursor`` is
    set only when the provider says there is a next page."""

    items: list[dict[str, Any]]
    next_cursor: str | None


class MetaApi(Protocol):
    name: str

    def authorization_url(self, *, state: str) -> str: ...
    def exchange_code(self, code: str) -> TokenGrant: ...
    def list_accounts(self, token: str) -> list[dict[str, str]]: ...
    def get_profile(self, token: str, ig_user_id: str) -> dict[str, Any]: ...
    def list_media(self, token: str, ig_user_id: str, limit: int) -> list[dict[str, Any]]: ...
    def list_media_page(self, token: str, ig_user_id: str, *, limit: int, after: str | None = None,
                        until: int | None = None) -> MediaPage: ...
    def media_insights(self, token: str, media_id: str, metrics: tuple[str, ...]) -> dict[str, Any]: ...


def classify_error(status: int, body: Any) -> MetaError:
    """Map a Graph API error to a stable code. Codes 190 and 102 mean the token
    is no longer usable (expired, revoked, app removed, session invalid): the
    connection must be authorized again; retrying cannot help. 80001 and
    80002 are the Instagram/Pages business-use-case rate limits."""
    error = body.get("error") if isinstance(body, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    subcode = error.get("error_subcode") if isinstance(error, dict) else None
    if code in (190, 102):
        return MetaError("meta_token_invalid", meta_code=code, meta_subcode=subcode)
    if code in (4, 17, 32, 613, 80001, 80002) or status == 429:
        return MetaError("meta_rate_limited", retryable=True, meta_code=code, meta_subcode=subcode)
    if code == 10 or (isinstance(code, int) and 200 <= code <= 299):
        return MetaError("meta_permission_missing", meta_code=code, meta_subcode=subcode)
    if status >= 500 or code in (1, 2):
        return MetaError("meta_unavailable", retryable=True, meta_code=code, meta_subcode=subcode)
    return MetaError("meta_request_rejected", meta_code=code, meta_subcode=subcode)


Fetch = Callable[[str, dict[str, str]], tuple[int, Any]]


def _http_get(url: str, params: dict[str, str]) -> tuple[int, Any]:
    """GET returning ``(status, parsed JSON)``. The address carries secrets and
    tokens as Meta's API requires, so it is never logged and never put into
    an exception message."""
    request = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except (urllib.error.URLError, TimeoutError, OSError):
        raise MetaError("meta_unavailable", retryable=True) from None
    try:
        return status, json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return status, None


class LiveMeta:
    name = "live"

    def __init__(self, *, app_id: str, app_secret: str, config_id: str, redirect_uri: str,
                 graph_version: str, fetch: Fetch = _http_get) -> None:
        self._app_id, self._app_secret = app_id, app_secret
        self._config_id, self._redirect_uri = config_id, redirect_uri
        self._base = f"{GRAPH_HOST}/{graph_version}"
        self._fetch = fetch

    def _get(self, path: str, params: dict[str, str]) -> Any:
        status, body = self._fetch(f"{self._base}/{path}", params)
        if status != 200 or not isinstance(body, dict) or "error" in body:
            raise classify_error(status, body)
        return body

    def authorization_url(self, *, state: str) -> str:
        return DIALOG_URL + "?" + urllib.parse.urlencode({
            "client_id": self._app_id, "config_id": self._config_id,
            "redirect_uri": self._redirect_uri, "response_type": "code", "state": state,
        })

    def exchange_code(self, code: str) -> TokenGrant:
        granted = self._get("oauth/access_token", {
            "client_id": self._app_id, "client_secret": self._app_secret,
            "redirect_uri": self._redirect_uri, "code": code,
        })
        token = granted.get("access_token")
        if not isinstance(token, str) or not token:
            raise MetaError("meta_request_rejected")
        # What was actually granted, from Meta, not from what was asked for.
        inspected = self._get("debug_token", {
            "input_token": token, "access_token": f"{self._app_id}|{self._app_secret}",
        }).get("data")
        if not isinstance(inspected, dict) or inspected.get("is_valid") is not True:
            raise MetaError("meta_token_invalid")
        if str(inspected.get("app_id")) != self._app_id:
            raise MetaError("meta_request_rejected")
        expires = inspected.get("expires_at")
        expiry_known = isinstance(expires, int) and not isinstance(expires, bool)
        business = self._get("me", {"fields": "client_business_id", "access_token": token})
        return TokenGrant(
            access_token=token,
            expires_at=expires if expiry_known and expires > 0 else None,
            expiry_known=expiry_known,
            scopes=tuple(sorted(str(s) for s in inspected.get("scopes") or [])),
            client_business_id=str(business["client_business_id"]) if business.get("client_business_id") else None,
        )

    def list_accounts(self, token: str) -> list[dict[str, str]]:
        body = self._get("me/assigned_instagram_accounts", {"fields": "id,username", "access_token": token})
        return [
            {"id": str(row["id"]), "username": str(row.get("username") or "")}
            for row in body.get("data") or [] if isinstance(row, dict) and row.get("id")
        ]

    def get_profile(self, token: str, ig_user_id: str) -> dict[str, Any]:
        return self._get(urllib.parse.quote(ig_user_id, safe=""),
                         {"fields": ",".join(PROFILE_FIELDS), "access_token": token})

    def list_media(self, token: str, ig_user_id: str, limit: int) -> list[dict[str, Any]]:
        body = self._get(urllib.parse.quote(ig_user_id, safe="") + "/media", {
            "fields": ",".join(MEDIA_FIELDS), "limit": str(limit), "access_token": token,
        })
        return [row for row in body.get("data") or [] if isinstance(row, dict)][:limit]

    def list_media_page(self, token: str, ig_user_id: str, *, limit: int, after: str | None = None,
                        until: int | None = None) -> MediaPage:
        """One page, newest first. Inside one run the caller follows ``after``;
        a new run starts from ``until`` (Unix seconds) because Meta documents
        that stored cursors stop working once media is added or deleted."""
        params = {"fields": ",".join(MEDIA_FIELDS), "limit": str(limit), "access_token": token}
        if after:
            params["after"] = after
        elif until is not None:
            params["until"] = str(int(until))
        body = self._get(urllib.parse.quote(ig_user_id, safe="") + "/media", params)
        # Never cut to ``limit``: the cursor already points past everything
        # returned, so a cut item would be lost.
        items = [row for row in body.get("data") or [] if isinstance(row, dict)]
        paging = body.get("paging") if isinstance(body.get("paging"), dict) else {}
        cursors = paging.get("cursors") if isinstance(paging.get("cursors"), dict) else {}
        cursor = cursors.get("after")
        # A cursor without ``paging.next`` does not mean another page exists.
        has_next = bool(paging.get("next")) and isinstance(cursor, str) and 0 < len(cursor) <= 2000
        return MediaPage(items=items, next_cursor=cursor if has_next else None)

    def media_insights(self, token: str, media_id: str, metrics: tuple[str, ...]) -> dict[str, Any]:
        body = self._get(urllib.parse.quote(media_id, safe="") + "/insights",
                         {"metric": ",".join(metrics), "access_token": token})
        values: dict[str, Any] = {}
        for row in body.get("data") or []:
            if not isinstance(row, dict) or not isinstance(row.get("name"), str):
                continue
            series = row.get("values")
            if isinstance(series, list) and series and isinstance(series[0], dict):
                values[row["name"]] = series[0].get("value")
        return values
