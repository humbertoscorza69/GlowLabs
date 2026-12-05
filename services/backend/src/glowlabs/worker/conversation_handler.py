"""Handler of the ``conversation_flow`` job kind. Runs inside the handler child
process: no database, no GlowLabs configuration, no network. The event and the
flow name arrive in the task document; the result says what the platform
should record. The only transport that exists delivers nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from glowlabs.conversations.transport import get_transport
from glowlabs.domain.conversation import STAGES, run_event


def run(task: dict[str, Any], emit: Callable[[dict], None]) -> int:
    job_input: dict[str, Any] = dict(task.get("input") or {})
    emit({"type": "progress", "percent": 10, "stage": STAGES[0]})
    try:
        transport = get_transport(job_input.get("transport"))
        result = run_event(
            event=job_input.get("event"), flow_name=str(job_input.get("flow")), transport=transport,
        )
    except ValueError as exc:
        code = str(exc) if str(exc).replace("_", "").isalpha() else "invalid_job_input"
        emit({"type": "error", "code": code, "retryable": False})
        return 2
    emit({"type": "progress", "percent": 80, "stage": STAGES[1]})
    emit({"type": "result", "result": result})
    return 0
