"""Handler of the ``evidence_brief`` job kind: one provider call per attempt.
Runs inside the handler child process (no database, no GlowLabs
configuration); brand, goal snapshot and evidence set name arrive in the task
document, all of them the tenant's own.

Same line protocol as ``summary_handler``. The stored result is composed here
from the platform's own goal and evidence plus the validated provider answer;
a rejected answer is written nowhere.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from glowlabs.domain.brief import KIND, OUTPUT_SCHEMA, STAGES, compose_result, output_problem
from glowlabs.domain.synthetic_evidence import evidence_set
from glowlabs.providers import get_provider
from glowlabs.providers.base import ProviderError, ProviderTask, UnknownProvider


def run(task: dict[str, Any], emit: Callable[[dict], None]) -> int:
    try:
        provider = get_provider(task.get("provider"))
    except UnknownProvider:
        emit({"type": "error", "code": "provider_not_configured", "retryable": False})
        return 2

    job_input: dict[str, Any] = dict(task.get("input") or {})
    goal = job_input.get("goal")
    evidence = evidence_set(str(job_input.get("evidence_set")))
    if not isinstance(goal, dict) or evidence is None:
        emit({"type": "error", "code": "invalid_job_input", "retryable": False})
        return 2

    provider_task = ProviderTask(
        organization_id=str(task["brand"]["organization_id"]),
        job_id=str(task["job_id"]),
        attempt=int(task.get("attempt", 1)),
        task_kind=KIND,
        input={**job_input, "brand": task["brand"], "evidence": evidence},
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
    if output_problem(output, goal, evidence) is not None:
        emit({"type": "error", "code": "invalid_output", "retryable": False})
        return 1

    emit({"type": "result", "result": compose_result(
        generator=provider.name, brand=task["brand"], goal=goal, evidence=evidence, output=output,
    )})
    return 0
