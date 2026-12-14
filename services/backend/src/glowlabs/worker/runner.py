"""Run one job attempt as a child process, with cancellation, timeout and
resource measurement.

No shell is involved: the command is an argument list. On stop, the whole
process tree is killed (the handler and anything it spawned). On Windows the
tree lives in a Job Object (see ``winjob``), which is also where CPU and
memory figures come from; where that is unavailable the figures are recorded
as not measured rather than guessed.
"""

from __future__ import annotations

import json
import math
import os
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import psutil


@dataclass
class RunOutcome:
    # result | error | crashed | timeout | cancel | lost | shutdown
    kind: str
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    # The handler's one ``usage`` line (provider kinds), already validated.
    usage: dict[str, Any] | None = None
    pid: int | None = None
    tree_killed: bool = False
    survivors: int = 0
    process_count: int | None = None
    duration_ms: int | None = None
    cpu_user_ms: int | None = None
    cpu_system_ms: int | None = None
    peak_memory_bytes: int | None = None
    resources_null_reason: str | None = None
    stderr_tail: str = field(default="", repr=False)


def _tree(pid: int) -> list[psutil.Process]:
    try:
        parent = psutil.Process(pid)
        return parent.children(recursive=True) + [parent]
    except psutil.NoSuchProcess:
        return []


def kill_process_tree(pid: int, grace_seconds: float = 5.0) -> int:
    """Kill ``pid`` and all descendants. Returns how many are still alive."""
    procs = _tree(pid)
    for proc in procs:
        try:
            proc.kill()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(procs, timeout=grace_seconds)
    return len(alive)


def _new_job_object():
    """A Job Object on Windows; ``None`` elsewhere or if creation fails."""
    if sys.platform != "win32":
        return None
    try:
        from glowlabs.worker.winjob import JobObject

        return JobObject()
    except OSError:
        return None


_USAGE_KEYS = frozenset({
    "usage_source", "input_tokens", "output_tokens", "tokens_null_reason", "cost_amount",
    "cost_currency", "cost_kind", "cost_null_reason", "reported_model",
})


def _text(value: Any, limit: int) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= limit


def parse_usage(raw: Any) -> dict[str, Any] | None:
    """Validate a handler's ``usage`` document. ``None`` if it is not usable:
    a handler is never trusted to write the usage ledger unchecked."""
    if not isinstance(raw, dict) or not set(raw) <= _USAGE_KEYS:
        return None
    usage = {key: raw.get(key) for key in _USAGE_KEYS}
    if usage["usage_source"] not in ("provider_reported", "not_reported"):
        return None
    for key in ("input_tokens", "output_tokens"):
        value = usage[key]
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
            return None
    for key, limit in (("tokens_null_reason", 64), ("cost_null_reason", 64), ("reported_model", 120)):
        if usage[key] is not None and not _text(usage[key], limit):
            return None
    tokens_known = usage["input_tokens"] is not None and usage["output_tokens"] is not None
    if not tokens_known and usage["tokens_null_reason"] is None:
        return None
    cost = (usage["cost_amount"], usage["cost_currency"], usage["cost_kind"])
    if all(value is None for value in cost):
        if usage["cost_null_reason"] is None:
            return None
    else:
        amount, currency, kind = cost
        if not _text(amount, 30) or not _text(currency, 3) or kind not in ("actual", "estimated", "allocated"):
            return None
        try:
            if not math.isfinite(float(amount)) or float(amount) < 0:
                return None
        except ValueError:
            return None
    return usage


# Above this a number is not carried as a wait at all, only as "too large".
# JSON integers have no size limit; converting a huge one to float raises.
RETRY_AFTER_CARRIED_MAX = 10**9


def _retry_after(message: dict[str, Any], error: dict[str, Any]) -> None:
    """Copy a provider's minimum wait into ``error``. A value that cannot be
    understood is flagged rather than dropped: the caller must not retry
    earlier than a minimum it could not read. Every check happens before any
    conversion to float, and integers are only ever compared."""
    if "retry_after_seconds" not in message:
        return
    value = message["retry_after_seconds"]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        error["retry_after_invalid"] = True
    elif isinstance(value, float) and not math.isfinite(value):
        error["retry_after_invalid"] = True
    elif value < 0:
        error["retry_after_invalid"] = True
    elif value > RETRY_AFTER_CARRIED_MAX:
        error["retry_after_too_large"] = True
    else:
        error["retry_after_seconds"] = float(value)


def _child_env() -> dict[str, str]:
    """The handler gets no GlowLabs configuration (database passwords etc.)."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GLOWLABS_")}
    env["PYTHONUTF8"] = "1"
    return env


def run_handler(
    command: list[str],
    task: dict[str, Any],
    *,
    timeout_seconds: float,
    stop_reason: Callable[[], str | None],
    on_progress: Callable[[int, str | None], None],
    poll_interval: float = 0.05,
    on_message: Callable[[dict[str, Any]], None] | None = None,
) -> RunOutcome:
    """Run the handler to completion or until told to stop.

    ``stop_reason`` is polled; a non-None value (``cancel``, ``lost`` or
    ``shutdown``) kills the process tree and becomes the outcome kind.
    ``on_message`` receives every ``{"type": "page"}`` line, in order, on the
    calling thread; without it such lines are ignored.
    """
    started = time.monotonic()
    job = _new_job_object()
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    proc = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        env=_child_env(),
        creationflags=flags,
    )
    if job is not None:
        try:
            job.assign(int(proc._handle))  # type: ignore[attr-defined]
        except OSError:
            job.close()
            job = None

    outcome = RunOutcome(kind="crashed", pid=proc.pid)
    protocol_error = False
    lines: queue.Queue[str] = queue.Queue()
    stderr_chunks: list[str] = []

    def pump(stream, sink: Callable[[str], None]) -> None:
        for line in stream:
            sink(line)

    readers = [
        threading.Thread(target=pump, args=(proc.stdout, lines.put), daemon=True),
        threading.Thread(target=pump, args=(proc.stderr, stderr_chunks.append), daemon=True),
    ]
    for reader in readers:
        reader.start()

    try:
        proc.stdin.write(json.dumps(task, ensure_ascii=False, default=str))
        proc.stdin.close()
    except OSError:
        pass  # the child died before reading; handled as a crash below

    def drain() -> None:
        nonlocal protocol_error
        while True:
            try:
                line = lines.get_nowait()
            except queue.Empty:
                return
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict):
                continue
            kind = message.get("type")
            if kind == "progress":
                on_progress(int(message.get("percent", 0)), message.get("stage"))
            elif kind == "page":
                if on_message is not None:
                    on_message(message)
            elif kind == "result" and isinstance(message.get("result"), dict):
                outcome.kind, outcome.result = "result", message["result"]
            elif kind == "error":
                outcome.kind = "error"
                outcome.error = {
                    "code": str(message.get("code", "handler_error")),
                    "retryable": bool(message.get("retryable", False)),
                }
                _retry_after(message, outcome.error)
            elif kind == "usage":
                usage = parse_usage(message.get("usage"))
                if usage is None or outcome.usage is not None:
                    protocol_error = True  # malformed, or a second usage line
                else:
                    outcome.usage = usage

    stopped: str | None = None
    while proc.poll() is None:
        drain()
        stopped = stop_reason()
        if stopped is None and time.monotonic() - started > timeout_seconds:
            stopped = "timeout"
        if stopped is not None:
            members = _tree(proc.pid)
            if job is not None:
                job.terminate()
            # Sweep with psutil as well: covers platforms without a Job Object
            # and anything spawned before the handler joined the job.
            kill_process_tree(proc.pid, grace_seconds=1.0)
            _, alive = psutil.wait_procs(members, timeout=5.0)
            outcome.survivors = len(alive)
            outcome.tree_killed = True
            break
        time.sleep(poll_interval)

    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass
    for reader in readers:
        reader.join(timeout=2)
    if stopped is None:
        drain()
        if outcome.kind == "result" and proc.returncode != 0:
            outcome.kind, outcome.result = "crashed", None
        if outcome.kind == "crashed":
            outcome.error = {"code": "handler_crashed", "retryable": True,
                             "exit_code": proc.returncode}
        if protocol_error:
            # Nothing the handler said about this attempt is used.
            outcome.kind, outcome.result, outcome.usage = "error", None, None
            outcome.error = {"code": "invalid_result", "retryable": False}
    else:
        # The result of a stopped attempt is dropped. A usage line it already
        # sent is kept: that provider call happened and was consumed.
        outcome.kind, outcome.result = stopped, None
        if stopped == "timeout":
            outcome.error = {"code": "attempt_timeout", "retryable": True}

    outcome.duration_ms = round((time.monotonic() - started) * 1000)
    if job is None:
        # Not measured: say so instead of recording zeros.
        outcome.resources_null_reason = "process_counters_unavailable"
    else:
        try:
            stats = job.stats()
            outcome.cpu_user_ms = stats.cpu_user_ms
            outcome.cpu_system_ms = stats.cpu_system_ms
            outcome.peak_memory_bytes = stats.peak_memory_bytes
            outcome.process_count = stats.total_processes
        except OSError:
            outcome.resources_null_reason = "process_counters_unavailable"
        finally:
            job.close()  # also kills anything still alive in the job

    outcome.stderr_tail = "".join(stderr_chunks)[-2000:]
    for stream in (proc.stdout, proc.stderr):
        try:
            stream.close()
        except OSError:
            pass
    return outcome
