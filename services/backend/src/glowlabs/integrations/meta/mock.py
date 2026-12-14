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
* anything else: the exchange is rejected.
"""

from __future__ import annotations

import urllib.parse
from typing import Any

from glowlabs.integrations.meta.api import (
    PERMISSION_BASIC,
    PERMISSION_INSIGHTS,
    MetaError,
    TokenGrant,
)

SCENARIOS = ("ok", "basic", "two", "none", "revoked")
ACCOUNTS = {
    "ok": [{"id": "17840000000000001", "username": "cafe.lumen.demo"}],
    "basic": [{"id": "17840000000000001", "username": "cafe.lumen.demo"}],
    "revoked": [{"id": "17840000000000001", "username": "cafe.lumen.demo"}],
    "two": [{"id": "17840000000000001", "username": "cafe.lumen.demo"},
            {"id": "17840000000000002", "username": "cafe.lumen.eventos"}],
    "none": [],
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


def _scenario(token: str) -> str:
    name = token.removeprefix("mock-token-")
    if not token.startswith("mock-token-") or name not in SCENARIOS:
        raise MetaError("meta_token_invalid", meta_code=190)
    return name


class MockMeta:
    name = "mock"

    def __init__(self, *, dialog_url: str, redirect_uri: str) -> None:
        self._dialog_url, self._redirect_uri = dialog_url, redirect_uri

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
        if name == "revoked":
            raise MetaError("meta_token_invalid", meta_code=190, meta_subcode=467)
        return name

    def get_profile(self, token: str, ig_user_id: str) -> dict[str, Any]:
        name = self._readable(token)
        account = next((a for a in ACCOUNTS[name] if a["id"] == ig_user_id), None)
        if account is None:
            raise MetaError("meta_permission_missing", meta_code=10)
        return {**account, **PROFILE}

    def list_media(self, token: str, ig_user_id: str, limit: int) -> list[dict[str, Any]]:
        self.get_profile(token, ig_user_id)
        return [dict(row) for row in MEDIA[:limit]]

    def media_insights(self, token: str, media_id: str, metrics: tuple[str, ...]) -> dict[str, Any]:
        if self._readable(token) == "basic":
            raise MetaError("meta_permission_missing", meta_code=10)
        known = INSIGHTS.get(media_id)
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
