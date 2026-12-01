"""Provider contract (F2-01): what the platform asks of an AI provider and
what it gets back. No provider-specific code lives here.

Unknown values are ``None`` next to a reason, never a fabricated zero. A
provider's output is untrusted until the caller has validated it against
``ProviderTask.output_schema``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

TASK_SCHEMA_VERSION = "provider_task.v1"
USAGE_SOURCES = ("provider_reported", "not_reported")
COST_KINDS = ("actual", "estimated", "allocated")

# Reasons a provider-related figure can be unknown.
PROVIDER_DID_NOT_REPORT = "provider_did_not_report"
NOT_APPLICABLE_SUBSCRIPTION = "not_applicable_subscription"
ATTEMPT_DID_NOT_COMPLETE = "attempt_did_not_complete"


@dataclass(frozen=True)
class Availability:
    installed: bool
    version: str | None
    # None: cannot be known without executing a task.
    authenticated: bool | None
    capabilities: tuple[str, ...]
    # Human-readable and never a secret.
    evidence: str


@dataclass(frozen=True)
class ProviderTask:
    organization_id: str
    job_id: str
    attempt: int
    task_kind: str
    input: dict[str, Any]
    output_schema: dict[str, Any]
    deadline_seconds: int
    # A non-secret label of who runs the task; never a token.
    principal_ref: str
    # What the caller asked for. Passed through, never interpreted here.
    requested_model: str | None = None
    schema_version: str = TASK_SCHEMA_VERSION


@dataclass(frozen=True)
class ProviderUsage:
    usage_source: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    tokens_null_reason: str | None = None
    # Decimal as a string, never a float.
    cost_amount: str | None = None
    cost_currency: str | None = None
    cost_kind: str | None = None
    cost_null_reason: str | None = None

    def __post_init__(self) -> None:
        if self.usage_source not in USAGE_SOURCES:
            raise ValueError("unknown usage_source")
        tokens_known = self.input_tokens is not None and self.output_tokens is not None
        if not tokens_known and not self.tokens_null_reason:
            raise ValueError("unknown token counts need a reason")
        cost = (self.cost_amount, self.cost_currency, self.cost_kind)
        if any(v is not None for v in cost) and any(v is None for v in cost):
            raise ValueError("cost amount, currency and kind go together")
        if self.cost_amount is None and not self.cost_null_reason:
            raise ValueError("an unknown cost needs a reason")
        if self.cost_kind is not None and self.cost_kind not in COST_KINDS:
            raise ValueError("unknown cost_kind")


@dataclass(frozen=True)
class ProviderResult:
    # Untrusted: a parsed JSON value, or raw text the caller still has to parse.
    output: Any
    # The model the provider says it used; None if it did not say.
    reported_model: str | None
    usage: ProviderUsage


class ProviderError(Exception):
    """Base of the typed errors. ``detail`` never contains task input or output."""

    code = "provider_error"
    retryable = False

    def __init__(self, detail: str = "") -> None:
        super().__init__(detail or self.code)
        self.detail = detail


class ProviderAuthRequired(ProviderError):
    code = "auth_required"


class ProviderRateLimited(ProviderError):
    code = "rate_limited"
    retryable = True

    def __init__(self, retry_after_seconds: float | None = None, detail: str = "") -> None:
        super().__init__(detail)
        # The provider's minimum wait before the next call, if it gave one.
        self.retry_after_seconds = retry_after_seconds


class ProviderTimeout(ProviderError):
    code = "provider_timeout"
    retryable = True


class ProviderUnavailable(ProviderError):
    code = "provider_unavailable"
    retryable = True


class ProviderMalformedOutput(ProviderError):
    code = "invalid_output"


class AIProvider(Protocol):
    name: str

    def check_availability(self) -> Availability: ...

    def execute(self, task: ProviderTask) -> ProviderResult: ...


class UnknownProvider(Exception):
    """No provider with that name exists (or none is configured)."""
