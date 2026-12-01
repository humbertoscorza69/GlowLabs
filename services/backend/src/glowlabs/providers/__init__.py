"""AI providers. Exactly one exists: the deterministic, offline fake."""

from __future__ import annotations

from glowlabs.providers.base import AIProvider, UnknownProvider
from glowlabs.providers.fake import FakeProvider

PROVIDER_NAMES = ("fake",)


def get_provider(name: str | None) -> AIProvider:
    if name == "fake":
        return FakeProvider()
    raise UnknownProvider(name)
