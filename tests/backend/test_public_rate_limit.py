"""Request-rate limits of the public endpoints (client connection link and
OAuth callback): per client address, global per endpoint, per link and hour.
Clock injected; no sleeps."""

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from conftest import ApiClient, scalar
from glowlabs.api.app import create_app
from glowlabs.api.ratelimit import RateLimiter, client_address
from test_instagram_client_link import LINK, create_link
from test_instagram_connection_api import CALLBACK


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make_app(meta_settings, app_engine, **limits):
    settings = meta_settings.model_copy(update={"trusted_proxy_hops": 1, **limits})
    app = create_app(settings, app_engine)
    clock = Clock()
    app.state.public_limiter.clock = clock
    return app, clock, settings


def from_address(app, address: str) -> TestClient:
    return TestClient(app, headers={"X-Forwarded-For": address})


def body_without_id(response) -> dict:
    data = response.json()
    data["error"].pop("correlation_id")
    return data


# --- the limiter itself -------------------------------------------------------------------------


def test_limit_window_recovery_and_independent_addresses():
    clock = Clock()
    limiter = RateLimiter(100, clock)
    hit = lambda address: limiter.hit("inspect", address, per_address=2, global_limit=100, window=60)  # noqa: E731
    assert [hit("1.1.1.1"), hit("1.1.1.1")] == [None, None]
    assert hit("1.1.1.1") == 60
    clock.now += 45
    assert hit("1.1.1.1") == 15  # what is left of the window
    assert hit("2.2.2.2") is None  # another address has its own counter
    assert limiter.hit("start", "1.1.1.1", per_address=2, global_limit=100, window=60) is None
    clock.now += 15
    assert hit("1.1.1.1") is None  # a new window


def test_global_ceiling_and_bounded_memory():
    clock = Clock()
    limiter = RateLimiter(3, clock)
    results = [limiter.hit("callback", f"10.0.0.{n}", per_address=5, global_limit=4, window=60)
               for n in range(10)]
    assert results[:4] == [None] * 4 and all(r == 60 for r in results[4:])
    assert len(limiter) == 3  # never more counters than the bound
    clock.now += 60
    assert limiter.hit("callback", "10.0.0.99", per_address=5, global_limit=4, window=60) is None


def _request(peer: str, forwarded: list[str]) -> Request:
    headers = [(b"x-forwarded-for", value.encode()) for value in forwarded]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "client": (peer, 1)})


@pytest.mark.parametrize("hops, forwarded, expected", [
    (0, ["9.9.9.9"], "127.0.0.1"),                      # nothing trusted: the socket peer
    (1, ["6.6.6.6, 9.9.9.9"], "9.9.9.9"),               # one appending proxy: the right-most entry
    (1, ["6.6.6.6", "9.9.9.9"], "9.9.9.9"),             # repeated headers are one list
    (2, ["6.6.6.6, 9.9.9.9, 10.1.1.1"], "9.9.9.9"),
    (2, ["9.9.9.9"], "127.0.0.1"),                      # fewer entries than hops
    (1, ["not-an-address"], "127.0.0.1"),
    (1, [], "127.0.0.1"),
    (1, ["2001:db8:1:2::5"], "2001:db8:1:2::/64"),      # IPv6 grouped by /64
    (1, ["[2001:db8:1:2:aaaa::1]"], "2001:db8:1:2::/64"),
    (1, ["::ffff:9.9.9.9"], "9.9.9.9"),
])
def test_client_address_trusts_only_the_configured_hops(hops, forwarded, expected):
    assert client_address(_request("127.0.0.1", forwarded), hops) == expected


# --- the endpoints ----------------------------------------------------------------------------------


def test_inspect_limit_answers_429_and_hides_whether_the_link_exists(
        malice, meta_settings, app_engine, ids, owner_engine):
    token, _ = create_link(malice, ids)
    app, clock, _ = make_app(meta_settings, app_engine, rate_limit_inspect_per_address=2)
    client = from_address(app, "203.0.113.7")
    assert client.post(LINK + "/inspect", json={"token": "z" * 43}).json() == {"status": "invalid"}
    assert client.post(LINK + "/inspect", json={"token": "y" * 43}).status_code == 200
    unknown = client.post(LINK + "/inspect", json={"token": "z" * 43})
    known = client.post(LINK + "/inspect", json={"token": token})
    for response in (unknown, known):
        assert response.status_code == 429
        assert response.headers["retry-after"] == "60"
        assert response.json()["error"]["code"] == "rate_limited"
        assert response.json()["error"]["retryable"] is True
    assert body_without_id(unknown) == body_without_id(known)
    assert dict(unknown.headers).keys() == dict(known.headers).keys()
    # The limited request with the real link did no database work at all.
    assert scalar(owner_engine, "SELECT opened_at FROM instagram_invitations") is None
    assert from_address(app, "203.0.113.8").post(LINK + "/inspect", json={"token": token}).status_code == 200
    clock.now += 60
    assert client.post(LINK + "/inspect", json={"token": token}).status_code == 200


def test_spoofed_forwarded_entries_do_not_escape_the_limit(meta_settings, app_engine):
    app, _clock, _ = make_app(meta_settings, app_engine, rate_limit_result_per_address=3)
    codes = [from_address(app, f"198.51.100.{n}, 203.0.113.9").get(LINK + "/result").status_code
             for n in range(6)]
    assert codes == [200, 200, 200, 429, 429, 429]


def test_global_ceiling_holds_against_many_addresses(meta_settings, app_engine):
    app, _clock, _ = make_app(meta_settings, app_engine, rate_limit_global_per_endpoint=4)
    codes = [from_address(app, f"198.51.100.{n}").get(LINK + "/result").status_code for n in range(6)]
    assert codes == [200] * 4 + [429] * 2


def test_without_trusted_hops_every_request_counts_as_the_proxy(meta_settings, app_engine):
    app, _clock, _ = make_app(meta_settings, app_engine, trusted_proxy_hops=0,
                              rate_limit_result_per_address=2)
    codes = [from_address(app, f"198.51.100.{n}").get(LINK + "/result").status_code for n in range(3)]
    assert codes == [200, 200, 429]


def test_a_limited_callback_redirects_to_the_result_page(meta_settings, app_engine):
    app, clock, settings = make_app(meta_settings, app_engine, rate_limit_callback_per_address=1)
    client = from_address(app, "203.0.113.20")
    first = client.get(CALLBACK, params={"state": "s" * 43, "code": "c"}, follow_redirects=False)
    assert first.status_code == 303 and "rate_limited" not in first.headers["location"]
    limited = client.get(CALLBACK, params={"state": "s" * 43, "code": "c"}, follow_redirects=False)
    assert limited.status_code == 303
    assert limited.headers["location"] == f"{settings.web_base_url}/connect/result?outcome=rate_limited"
    assert limited.headers["retry-after"] == "60"
    clock.now += 61
    assert "rate_limited" not in client.get(CALLBACK, params={"state": "s" * 43},
                                            follow_redirects=False).headers["location"]


def test_start_is_limited_per_address_and_per_link(malice, meta_settings, app_engine, ids, owner_engine):
    token, _ = create_link(malice, ids)
    app, clock, _ = make_app(meta_settings, app_engine, rate_limit_start_per_address=2,
                             client_link_starts_per_hour=3)
    client = from_address(app, "203.0.113.30")
    assert [client.post(LINK + "/start", json={"token": token}).status_code for _ in range(3)] == [200, 200, 429]
    # Another address may start, until the link's own hourly cap.
    other = from_address(app, "203.0.113.31")
    assert other.post(LINK + "/start", json={"token": token}).status_code == 200
    capped = other.post(LINK + "/start", json={"token": token})
    assert capped.status_code == 429 and capped.json()["error"]["code"] == "rate_limited"
    assert capped.json()["error"]["details"] == [{"field": "token", "code": "link_rate_limited"}]
    assert 3500 <= int(capped.headers["retry-after"]) <= 3601
    assert scalar(owner_engine, "SELECT count(*) FROM instagram_invitation_states") == 3
    # The window of the address recovers; the link's hourly cap does not.
    clock.now += 60
    assert client.post(LINK + "/start", json={"token": token}).status_code == 429


def test_settings_are_validated(meta_settings):
    with pytest.raises(ValueError, match="TRUSTED_PROXY_HOPS"):
        type(meta_settings)(**{**meta_settings.model_dump(), "trusted_proxy_hops": 9})
    with pytest.raises(ValueError, match="RATE_LIMIT_START_PER_ADDRESS"):
        type(meta_settings)(**{**meta_settings.model_dump(), "rate_limit_start_per_address": 0})


def test_member_endpoints_are_not_limited(meta_settings, app_engine, ids):
    app, _clock, _ = make_app(meta_settings, app_engine, rate_limit_global_per_endpoint=1)
    member = ApiClient(app, "owner@aurora.test")
    base = f"/api/v1/orgs/{ids['org_a']}/brands/{ids['brand_a']}/instagram"
    assert all(member.get(base).status_code == 200 for _ in range(5))
