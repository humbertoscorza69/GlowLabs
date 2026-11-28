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
) -> RunOutcome:
    """Run the handler to completion or until told to stop.

    ``stop_reason`` is polled; a non-None value (``cancel``, ``lost`` or
    ``shutdown``) kills the process tree and becomes the outcome kind.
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
            elif kind == "result" and isinstance(message.get("result"), dict):
                outcome.kind, outcome.result = "result", message["result"]
            elif kind == "error":
                outcome.kind = "error"
                outcome.error = {
                    "code": str(message.get("code", "handler_error")),
                    "retryable": bool(message.get("retryable", False)),
                }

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
    else:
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
