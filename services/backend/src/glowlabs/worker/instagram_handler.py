"""Handler of the ``instagram_sync`` job kind. Runs inside the handler child
process: no database and no GlowLabs configuration. The access token arrives
on standard input with the task and is used for read calls only; it is never
printed, and the result contains no token.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from glowlabs.domain.instagram_sync import STAGES, run_sync
from glowlabs.integrations.meta.api import LiveMeta, MetaApi, MetaError
from glowlabs.integrations.meta.mock import MockMeta


def reader(mode: str, graph_version: str) -> MetaApi:
    """A boundary that can only read: it holds no app secret."""
    if mode == "mock":
        return MockMeta(dialog_url="", redirect_uri="")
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
