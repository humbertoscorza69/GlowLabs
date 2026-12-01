"""Handler of the ``structured_summary`` job kind: one provider call per
attempt. Runs inside the handler child process (no database, no GlowLabs
configuration); the provider name arrives in the task document.

Lines written, in order: ``progress``; then either ``error`` (the provider
raised: nothing is known about usage) or ``usage`` followed by ``result`` or
by ``error`` (the provider answered but its output was rejected). Rejected
output is never written anywhere.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from glowlabs.domain.summary import KIND, OUTPUT_SCHEMA, STAGES, output_problem
from glowlabs.providers import get_provider
from glowlabs.providers.base import ProviderError, ProviderTask, UnknownProvider


def run(task: dict[str, Any], emit: Callable[[dict], None]) -> int:
    try:
        provider = get_provider(task.get("provider"))
    except UnknownProvider:
        emit({"type": "error", "code": "provider_not_configured", "retryable": False})
        return 2

    job_input: dict[str, Any] = dict(task.get("input") or {})
    provider_task = ProviderTask(
        organization_id=str(task["brand"]["organization_id"]),
        job_id=str(task["job_id"]),
        attempt=int(task.get("attempt", 1)),
        task_kind=KIND,
        input={**job_input, "brand": task["brand"]},
        output_schema=OUTPUT_SCHEMA,
        deadline_seconds=int(job_input.get("deadline_seconds", 5)),
        principal_ref=provider.name,
        requested_model=job_input.get("requested_model"),
    )

    emit({"type": "progress", "percent": 10, "stage": STAGES[0]})
    try:
        result = provider.execute(provider_task)
    except ProviderError as exc:
        message: dict[str, Any] = {"type": "error", "code": exc.code, "retryable": exc.retryable}
        retry_after = getattr(exc, "retry_after_seconds", None)
        if retry_after is not None:
            message["retry_after_seconds"] = retry_after
        emit(message)
        return 1

    emit({"type": "usage", "usage": {**asdict(result.usage), "reported_model": result.reported_model}})
    emit({"type": "progress", "percent": 80, "stage": STAGES[1]})

    output = result.output
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except json.JSONDecodeError:
            output = None
    if output_problem(output) is not None:
        emit({"type": "error", "code": "invalid_output", "retryable": False})
        return 1

    emit({"type": "result", "result": output})
    return 0
