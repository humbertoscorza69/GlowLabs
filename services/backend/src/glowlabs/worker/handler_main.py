"""Job handler child process.

The worker starts this as a separate process per attempt, so that cancelling a
job terminates real work (the process tree), not just a flag. It receives the
task as one JSON document on stdin and writes JSON lines to stdout:

    {"type": "progress", "percent": 33, "stage": "normalize"}
    {"type": "usage", "usage": {...}}                  (at most one; provider kinds)
    {"type": "page", "page": {...}}                    (instagram_history, one per page)
    {"type": "result", "result": {...}}
    {"type": "error", "code": "...", "retryable": false, "retry_after_seconds": 2}

``retry_after_seconds`` is optional: the minimum wait a provider asked for.
It has no database access and no GlowLabs secrets in its environment.
"""

from __future__ import annotations

import json
import sys
import time

from glowlabs.domain.snapshot import STAGES, build_snapshot


def emit(message: dict) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    task = json.loads(sys.stdin.read())
    kind = task.get("kind")
    if kind == "structured_summary":
        from glowlabs.worker import summary_handler

        return summary_handler.run(task, emit)
    if kind == "evidence_brief":
        from glowlabs.worker import brief_handler

        return brief_handler.run(task, emit)
    if kind == "instagram_sync":
        from glowlabs.worker import instagram_handler

        return instagram_handler.run(task, emit)
    if kind == "instagram_history":
        from glowlabs.worker import instagram_handler

        return instagram_handler.run_history_task(task, emit)
    if kind == "conversation_flow":
        from glowlabs.worker import conversation_handler

        return conversation_handler.run(task, emit)
    if kind != "brand_snapshot":
        emit({"type": "error", "code": "unknown_job_kind", "retryable": False})
        return 2

    delay = max(0, int(task.get("step_delay_ms", 0))) / 1000
    # The computation is tiny; stages exist so progress and cancellation are
    # observable. Pacing is optional and off by default.
    for index, stage in enumerate(STAGES):
        emit({"type": "progress", "percent": round(100 * index / len(STAGES)), "stage": stage})
        if delay:
            time.sleep(delay)

    emit({"type": "result", "result": build_snapshot(task["brand"])})
    return 0


if __name__ == "__main__":
    sys.exit(main())
