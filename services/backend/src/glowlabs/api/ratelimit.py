"""Request-rate limits of the public, session-less endpoints: the client
connection link (``inspect``, ``start``, ``result``) and the OAuth callback.

In-process and in memory, like ``LoginThrottle``: GlowLabs runs exactly one
backend process on one server (the owner's PC). Counters reset when the API
restarts and are not shared between processes; move them to a shared store
before a second API process is ever started.

Three layers, all answered with ``429`` and ``Retry-After``:

* per client address and endpoint, fixed window (``rate_limit_*`` settings);
* a global ceiling per endpoint, whatever the address, so a flood from many
  addresses cannot fill tables (``rate_limit_global_per_endpoint``);
* for ``start`` only, states created per link per hour, counted in the
  database by the route (``client_link_starts_per_hour``).

Memory is bounded: at most ``rate_limit_max_addresses`` address counters are
kept; when full, the least recently used one is dropped. Dropping a counter
can only let that address in sooner; the global ceiling still holds.

The limit is checked before any database work, so a limited request cannot
tell a known link from an unknown one.
"""

from __future__ import annotations

import ipaddress
import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from glowlabs.api.errors import ApiError, _envelope

ENDPOINTS = ("inspect", "start", "result", "callback")
# X-Forwarded-For entries looked at, from the right; the rest is ignored.
MAX_FORWARDED_ENTRIES = 32


class RateLimited(ApiError):
    """``429 rate_limited``. ``redirect`` set: answered as a redirect to the
    client's result page instead of JSON (the OAuth callback)."""

    def __init__(self, retry_after: int, *, redirect: str | None = None,
                 details: list[dict] | None = None) -> None:
        super().__init__(429, "rate_limited", "Too many requests. Try again later.", retryable=True,
                         details=details)
        self.retry_after = max(1, int(retry_after))
        self.redirect = redirect


class _Window:
    __slots__ = ("start", "count")

    def __init__(self, start: float) -> None:
        self.start, self.count = start, 0


class RateLimiter:
    """Fixed-window counters per (endpoint, address) and per endpoint."""

    def __init__(self, max_keys: int = 10000, clock: Callable[[], float] = time.monotonic) -> None:
        self.max_keys = max(1, max_keys)
        self.clock = clock
        self._addresses: OrderedDict[tuple[str, str], _Window] = OrderedDict()
        self._global: dict[str, _Window] = {}
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return len(self._addresses)

    @staticmethod
    def _fresh(entry: _Window | None, now: float, window: float) -> _Window:
        if entry is None or now - entry.start >= window:
            return _Window(now)
        return entry

    def hit(self, endpoint: str, address: str, *, per_address: int, global_limit: int,
            window: float) -> int | None:
        """Count one request. ``None``: allowed. Otherwise the seconds until
        the window that refused it ends (nothing is counted then)."""
        with self._lock:
            now = self.clock()
            key = (endpoint, address)
            mine = self._fresh(self._addresses.get(key), now, window)
            everyone = self._fresh(self._global.get(endpoint), now, window)
            self._addresses[key] = mine
            self._addresses.move_to_end(key)
            self._global[endpoint] = everyone
            while len(self._addresses) > self.max_keys:
                self._addresses.popitem(last=False)
            for entry, limit in ((mine, per_address), (everyone, global_limit)):
                if entry.count >= limit:
                    return max(1, math.ceil(entry.start + window - now))
            mine.count += 1
            everyone.count += 1
            return None


def _address_key(value: str) -> str | None:
    """A normalised address; IPv6 grouped by its /64, which one subscriber
    usually holds whole. ``None`` when it is not an address."""
    try:
        address = ipaddress.ip_address(value.strip().strip("[]"))
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


def client_address(request: Request, trusted_hops: int) -> str:
    """The client's address. ``trusted_hops`` is how many reverse proxies in
    front of the web server append the address they received to
    ``X-Forwarded-For``; the address that many entries from the right is used.
    0, or a header with fewer entries, or an entry that is not an address:
    the socket peer. Entries further left are written by the client and never
    trusted."""
    peer = request.client.host if request.client else "unknown"
    fallback = _address_key(peer) or peer[:64]
    if trusted_hops <= 0:
        return fallback
    entries = [part.strip() for part in ",".join(request.headers.getlist("x-forwarded-for")).split(",")]
    entries = [part for part in entries if part][-MAX_FORWARDED_ENTRIES:]
    if len(entries) < trusted_hops:
        return fallback
    return _address_key(entries[-trusted_hops]) or fallback


def limit(endpoint: str) -> Callable[[Request], None]:
    """Route dependency enforcing the per-address and global limits of
    ``endpoint``. Declared on the route decorator, so it runs before the
    database connection is opened."""
    if endpoint not in ENDPOINTS:
        raise ValueError(endpoint)

    def dependency(request: Request) -> None:
        settings = request.app.state.settings
        limiter: RateLimiter = request.app.state.public_limiter
        retry = limiter.hit(
            endpoint, client_address(request, settings.trusted_proxy_hops),
            per_address=getattr(settings, f"rate_limit_{endpoint}_per_address"),
            global_limit=settings.rate_limit_global_per_endpoint,
            window=settings.rate_limit_window_seconds,
        )
        if retry is not None:
            redirect = (f"{settings.web_base_url}/connect/result?outcome=rate_limited"
                        if endpoint == "callback" else None)
            raise RateLimited(retry, redirect=redirect)

    return dependency


def install(app: FastAPI) -> None:
    app.state.public_limiter = RateLimiter(app.state.settings.rate_limit_max_addresses)

    @app.exception_handler(RateLimited)
    async def _limited(_: Request, exc: RateLimited) -> Response:
        headers = {"Retry-After": str(exc.retry_after), "Cache-Control": "no-store"}
        if exc.redirect:
            return RedirectResponse(exc.redirect, status_code=303, headers=headers)
        response: JSONResponse = _envelope(429, exc.code, exc.message, True, exc.details)
        response.headers.update(headers)
        return response
