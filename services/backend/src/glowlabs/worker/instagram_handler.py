"""Handlers of the ``instagram_sync`` and ``instagram_history`` job kinds. Run
inside the handler child process: no database and no GlowLabs configuration.
The access token arrives on standard input with the task and is used for read
calls only; it is never printed, and no page or result contains a token.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from glowlabs.domain.instagram_history import run_history
from glowlabs.domain.instagram_sync import STAGES, run_sync
from glowlabs.integrations.meta.api import LiveMeta, MetaApi, MetaError
from glowlabs.integrations.meta.mock import MockMeta


def reader(mode: str, graph_version: str, attempt: int = 1) -> MetaApi:
    """A boundary that can only read: it holds no app secret."""
    if mode == "mock":
        return MockMeta(dialog_url="", redirect_uri="", attempt=attempt)
    if mode == "live":
        return LiveMeta(app_id="", app_secret="", config_id="", redirect_uri="",
                        graph_version=graph_version)
    raise ValueError(mode)


def run(task: dict[str, Any], emit: Callable[[dict], None]) -> int:
    meta_task = task.get("meta")
    try:
        meta = reader(str(meta_task["mode"]), str(meta_task["graph_version"]))
        token, ig_user_id = str(meta_task["token"]), str(meta_task["ig_user_id"])
        scopes = [str(s) for s in meta_task["scopes"]]
    except (TypeError, KeyError, ValueError):
        emit({"type": "error", "code": "invalid_job_input", "retryable": False})
        return 2
    emit({"type": "progress", "percent": 10, "stage": STAGES[0]})
    try:
        result = run_sync(meta=meta, token=token, ig_user_id=ig_user_id, scopes=scopes)
    except MetaError as exc:
        emit({"type": "error", "code": exc.code, "retryable": exc.retryable})
        return 1
    emit({"type": "progress", "percent": 90, "stage": STAGES[2]})
    emit({"type": "result", "result": result})
    return 0


def run_history_task(task: dict[str, Any], emit: Callable[[dict], None]) -> int:
    """One attempt of a historical import: one ``page`` line per page, then
    the ``result`` line. A failed call ends the attempt with an ``error``
    line; the pages already sent are kept by the worker."""
    meta_task, history = task.get("meta"), task.get("history")
    try:
        attempt = int(history["attempt"])
        meta = reader(str(meta_task["mode"]), str(meta_task["graph_version"]), attempt)
        token, ig_user_id = str(meta_task["token"]), str(meta_task["ig_user_id"])
        scopes = [str(s) for s in meta_task["scopes"]]
        until = None if history["until"] is None else int(history["until"])
        page_size, remaining = int(history["page_size"]), int(history["remaining"])
        known_ids = [str(i) for i in history.get("known_ids") or []]
        boundary_skipped = int(history.get("boundary_skipped") or 0)
    except (TypeError, KeyError, ValueError):
        emit({"type": "error", "code": "invalid_job_input", "retryable": False})
        return 2
    try:
        result = run_history(meta, token, ig_user_id, scopes, until, page_size, remaining,
                             lambda page: emit({"type": "page", "page": page}),
                             known_ids=known_ids, boundary_skipped=boundary_skipped)
    except MetaError as exc:
        message: dict[str, Any] = {"type": "error", "code": exc.code, "retryable": exc.retryable}
        if exc.retry_after_seconds is not None:
            message["retry_after_seconds"] = exc.retry_after_seconds
        emit(message)
        return 1
    emit({"type": "result", "result": result})
    return 0
