"""Deterministic fake provider (F2-01).

A pure function of ``task.input`` and ``task.attempt``: no randomness, no
file, no socket, no child process, no environment variable, and no clock
other than waiting out a deadline. It calls nothing and costs nothing.

A green fake shows how the platform handles each outcome. It says nothing
about any real provider. The ``fake_*`` controls below are simulated-failure
switches for tests and demos; no other provider reads them.
"""

from __future__ import annotations

import time

from glowlabs.domain import brief
from glowlabs.domain.brief_template import draft_brief
from glowlabs.domain.summary import FAKE_BEHAVIORS, summarize_brand
from glowlabs.providers.base import (
    NOT_APPLICABLE_SUBSCRIPTION,
    PROVIDER_DID_NOT_REPORT,
    Availability,
    ProviderAuthRequired,
    ProviderRateLimited,
    ProviderResult,
    ProviderTask,
    ProviderTimeout,
    ProviderUnavailable,
    ProviderUsage,
)

FAKE_MODEL = "fake-deterministic-1"
# Constants of the fake, not a count of anything.
FAKE_INPUT_TOKENS = 42
FAKE_OUTPUT_TOKENS = 17

_REPORTED = ProviderUsage(
    usage_source="provider_reported",
    input_tokens=FAKE_INPUT_TOKENS,
    output_tokens=FAKE_OUTPUT_TOKENS,
    cost_null_reason=NOT_APPLICABLE_SUBSCRIPTION,
)
_NOT_REPORTED = ProviderUsage(
    usage_source="not_reported",
    tokens_null_reason=PROVIDER_DID_NOT_REPORT,
    cost_null_reason=PROVIDER_DID_NOT_REPORT,
)


class FakeProvider:
    name = "fake"

    def check_availability(self) -> Availability:
        return Availability(
            installed=True,
            version="1",
            authenticated=None,
            capabilities=("structured_summary", brief.KIND),
            evidence="built-in deterministic fake; offline; synthetic output only",
        )

    def execute(self, task: ProviderTask) -> ProviderResult:
        options = task.input
        is_brief = task.task_kind == brief.KIND
        # A brief is requested without simulated-outcome controls: it succeeds.
        behavior = options.get("fake_behavior", "ok" if is_brief else None)
        if behavior not in FAKE_BEHAVIORS:
            raise ProviderUnavailable("unknown fake behaviour")
        model = FAKE_MODEL if options.get("fake_report_model", True) else None

        if behavior == "hang":
            while True:  # until the worker kills this process
                time.sleep(3600)
        if behavior == "timeout":
            time.sleep(task.deadline_seconds)
            raise ProviderTimeout()
        if behavior == "auth_required":
            raise ProviderAuthRequired()
        if behavior == "unavailable":
            raise ProviderUnavailable()
        if behavior == "rate_limited" and task.attempt <= int(options.get("fake_fail_attempts", 0)):
            # Each attempt is a new process: the attempt number is the only state.
            raise ProviderRateLimited(float(options.get("fake_retry_after_seconds", 0)))

        if behavior == "invalid_json":
            return ProviderResult("Sure! Here is the summary: {title: ", model, _NOT_REPORTED)
        if behavior == "schema_mismatch":
            output = {"title": "", "points": [], "synthetic": True, "extra": "not allowed"}
            return ProviderResult(output, model, _NOT_REPORTED)

        usage = _NOT_REPORTED if behavior == "ok_usage_unavailable" else _REPORTED
        if is_brief:
            # A fixed template filled with the brand and the goal: not an AI.
            output = draft_brief(options.get("brand") or {}, options.get("goal") or {})
            return ProviderResult(output, model, usage)
        return ProviderResult(summarize_brand(options.get("brand") or {}), model, usage)
