"""Worker side of one ``instagram_history`` attempt (docs/instagram.md).

Before the handler starts: the import is loaded and marked running, and the
token is decrypted for the handler's standard input. While it runs: every
``page`` line is validated and stored in its own transaction, which first
proves ownership with the job's lease guard. A page that cannot be stored
stops the attempt at once, so the checkpoint never moves past media that was
not stored.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import Engine

from glowlabs.db.engine import tenant_tx
from glowlabs.domain import instagram_history
from glowlabs.instagram import history_store
from glowlabs.instagram import store as instagram_store
from glowlabs.jobs import queue
from glowlabs.jobs.queue import Claim, StaleLeaseError, Usage
from glowlabs.worker.runner import RunOutcome

STAGE = "history"
# What ``stop_reason`` reports when a page stopped the attempt.
PAGE_STOP = "history_page"


@dataclass
class Prepared:
    meta: dict[str, Any]
    history: dict[str, Any]


def prepare(engine: Engine, settings: Any, claim: Claim, job_input: dict[str, Any]) -> Prepared | None:
    """Load and start the import. ``None`` when the attempt was already failed
    here (nothing to run). Raises ``StaleLeaseError`` if ownership is gone."""
    try:
        with tenant_tx(engine, org_id=claim.organization_id) as conn:
            row = history_store.load_import(conn, job_id=claim.job_id, job_input=job_input)
            # Decrypted here, handed to the handler on its standard input,
            # and kept nowhere else.
            meta = instagram_store.load_for_sync(
                conn, job_input={"connection_id": str(row["connection_id"])}, settings=settings)
    except instagram_store.NotSyncable as exc:
        with tenant_tx(engine, org_id=claim.organization_id) as conn:
            status = queue.fail_attempt(
                conn, claim, error={"code": exc.code, "retryable": False}, retryable=False,
                retry_delay_seconds=0,
                usage=Usage(outcome="failed", duration_ms=0, resources_null_reason="handler_not_started"),
            )
            history_store.record_attempt_end(conn, org_id=claim.organization_id, job_id=claim.job_id,
                                             status=status, error_code=exc.code)
        return None
    with tenant_tx(engine, org_id=claim.organization_id) as conn:
        queue.report_progress(conn, claim, 0, STAGE)  # lease guard first
        history_store.mark_running(conn, job_id=claim.job_id)
        task = history_store.task_for(conn, row, claim.attempt)
    return Prepared(meta=meta, history=task)


class PageSink:
    """Stores the pages of one attempt, in order, on the worker's thread."""

    def __init__(self, engine: Engine, claim: Claim, *, ig_user_id: str, remaining: int) -> None:
        self.engine, self.claim, self.ig_user_id = engine, claim, ig_user_id
        self.remaining = remaining
        self.pages = self.items = self.percent = 0
        self.lost = False
        self.error: dict[str, Any] | None = None

    def _stop(self, stop: dict[str, str | None], error: dict[str, Any]) -> None:
        self.error = error
        stop["reason"] = stop["reason"] or PAGE_STOP

    def on_message(self, message: dict[str, Any], stop: dict[str, str | None]) -> None:
        if self.lost or self.error is not None:
            return  # the attempt is being stopped; nothing more is stored
        page = message.get("page")
        if instagram_history.page_problem(page, expected_index=self.pages, max_items=self.remaining):
            self._stop(stop, {"code": "invalid_result", "retryable": False})
            return
        try:
            with tenant_tx(self.engine, org_id=self.claim.organization_id) as conn:
                queue.report_progress(conn, self.claim, self.percent, STAGE)
                stored = history_store.store_page(conn, org_id=self.claim.organization_id,
                                                  job_id=self.claim.job_id, ig_user_id=self.ig_user_id,
                                                  page=page)
                total = stored["provider_media_count"]
                percent = (min(99, round(100 * stored["stored"] / total)) if total
                           else min(95, self.percent + 1))
                queue.report_progress(conn, self.claim, percent, STAGE)
        except StaleLeaseError:
            self.lost = True
            stop["reason"] = stop["reason"] or "lost"
            return
        except LookupError as exc:
            self._stop(stop, {"code": str(exc.args[0]) if exc.args else "invalid_result",
                              "retryable": False})
            return
        except Exception:  # noqa: BLE001 - never continue past a page that was not stored
            self._stop(stop, {"code": "history_page_not_stored", "retryable": True})
            return
        self.pages += 1
        self.items += len(page["items"])
        self.remaining -= len(page["items"]) + page.get("skipped", 0)
        self.percent = percent

    def settle(self, outcome: RunOutcome) -> RunOutcome:
        """The attempt's outcome as far as the pages are concerned. A page that
        could not be stored wins over a result; cancellation, shutdown and a
        lost lease keep their meaning."""
        if self.lost:
            outcome.kind, outcome.result = "lost", None
            return outcome
        if self.error is not None:
            if outcome.kind not in ("cancel", "shutdown", "lost"):
                outcome.kind, outcome.result, outcome.error = "error", None, dict(self.error)
            return outcome
        if outcome.kind == "result" and isinstance(outcome.result, dict) and (
                outcome.result.get("pages") != self.pages or outcome.result.get("items") != self.items):
            # The result must describe exactly the pages this worker stored.
            outcome.kind, outcome.result = "error", None
            outcome.error = {"code": "invalid_result", "retryable": False}
        return outcome


def record_end(conn: Any, claim: Claim, status: str, error_code: str | None,
               token_ref: str | None = None) -> None:
    history_store.record_attempt_end(conn, org_id=claim.organization_id, job_id=claim.job_id,
                                     status=status, error_code=error_code, token_ref=token_ref)
