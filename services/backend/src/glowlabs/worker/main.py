"""Persistent worker process.

    python -m glowlabs.worker.main

One job at a time: claim -> run the handler in a child process while a
heartbeat thread renews the lease and watches for cancellation -> commit the
outcome under the fencing-token guard. The worker connects as the restricted
``glowlabs_worker`` role and enters the job's tenant context for every read and
write; only the claim itself is cross-tenant (see migration 0002).
"""

from __future__ import annotations

import logging
import os
import signal
import socket
import sys
import threading
import time
import uuid
from typing import Any

from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from glowlabs.config import Settings, get_settings
from glowlabs.db.engine import make_engine, tenant_tx
from glowlabs.budgets import service as budgets
from glowlabs.domain.snapshot import SCHEMA_VERSION
from glowlabs.jobs import queue
from glowlabs.jobs.queue import Claim, StaleLeaseError, Usage
from glowlabs.worker.runner import RunOutcome, run_handler

logger = logging.getLogger("glowlabs.worker")

DEFAULT_HANDLER = [sys.executable, "-X", "utf8", "-m", "glowlabs.worker.handler_main"]
MAX_RETRY_DELAY_SECONDS = 300.0
BUDGET_SWEEP_SECONDS = 60.0

_BRAND_FIELDS = (
    "id, organization_id, version, name, slug, industry, description, audience,"
    " primary_locale, website_url, instagram_handle"
)


class Worker:
    def __init__(
        self,
        settings: Settings,
        engine: Engine | None = None,
        *,
        worker_id: str | None = None,
        handler_command: list[str] | None = None,
        lease_seconds: int | None = None,
        heartbeat_interval: float | None = None,
    ) -> None:
        self.settings = settings
        self.engine = engine or make_engine(settings, "worker")
        self.worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
        self.handler_command = handler_command or DEFAULT_HANDLER
        self.lease_seconds = lease_seconds or settings.worker_lease_seconds
        self.heartbeat_interval = heartbeat_interval or max(0.2, self.lease_seconds / 3)
        self.shutdown = threading.Event()

    # -- main loop ----------------------------------------------------------

    def run_forever(self) -> None:
        logger.info("worker %s started", self.worker_id)
        next_sweep = 0.0
        while not self.shutdown.is_set():
            try:
                if time.monotonic() >= next_sweep:
                    next_sweep = time.monotonic() + BUDGET_SWEEP_SECONDS
                    self.sweep_budgets()
                worked = self.run_once()
            except SQLAlchemyError as exc:
                # Database unavailable: keep the process alive and retry.
                logger.error("database error in worker loop: %s", type(exc).__name__)
                worked = False
            if not worked:
                self.shutdown.wait(self.settings.worker_poll_seconds)
        logger.info("worker %s stopped", self.worker_id)

    def sweep_budgets(self) -> int:
        """Close expired budget reservations whose operation will not report
        any more (released, or left for reconciliation if a charge may exist)."""
        with self.engine.begin() as conn:
            closed = budgets.expire_stale(conn)
        if closed:
            logger.info("closed %s expired budget reservation(s)", closed)
        return closed

    def run_once(self) -> bool:
        """Claim and process at most one job. Returns False if none was due."""
        with self.engine.begin() as conn:
            claim = queue.claim_next(conn, self.worker_id, self.lease_seconds)
        if claim is None:
            return False
        logger.info("claimed job %s attempt %s", claim.job_id, claim.attempt)
        try:
            self._process(claim)
        except StaleLeaseError:
            logger.warning("job %s: ownership lost, outcome discarded", claim.job_id)
        return True

    # -- one attempt --------------------------------------------------------

    def _process(self, claim: Claim) -> None:
        with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
            brand = conn.execute(
                text(
                    f"SELECT {_BRAND_FIELDS} FROM brands WHERE id ="
                    " (SELECT brand_id FROM jobs WHERE id = :job)"
                ),
                {"job": claim.job_id},
            ).mappings().first()
            kind = conn.execute(
                text("SELECT kind FROM jobs WHERE id = :job"), {"job": claim.job_id}
            ).scalar()

        if brand is None:
            with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
                queue.fail_attempt(
                    conn,
                    claim,
                    error={"code": "brand_not_found", "retryable": False},
                    retryable=False,
                    retry_delay_seconds=0,
                    usage=Usage(outcome="failed", duration_ms=0,
                                resources_null_reason="handler_not_started"),
                )
            return

        task = {
            "job_id": str(claim.job_id),
            "kind": kind,
            "schema_version": SCHEMA_VERSION,
            "brand": {k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in brand.items()},
            "step_delay_ms": self.settings.snapshot_step_delay_ms,
        }

        stop: dict[str, str | None] = {"reason": None}
        heartbeat_done = threading.Event()
        heartbeat = threading.Thread(
            target=self._heartbeat_loop, args=(claim, stop, heartbeat_done), daemon=True
        )
        heartbeat.start()

        def stop_reason() -> str | None:
            if stop["reason"] is None and self.shutdown.is_set():
                stop["reason"] = "shutdown"
            return stop["reason"]

        def on_progress(percent: int, stage: str | None) -> None:
            try:
                with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
                    queue.report_progress(conn, claim, percent, stage)
            except StaleLeaseError:
                stop["reason"] = stop["reason"] or "lost"
            except SQLAlchemyError:
                pass  # progress is best-effort; the heartbeat decides ownership

        try:
            outcome = run_handler(
                self.handler_command,
                task,
                timeout_seconds=self.settings.job_attempt_timeout_seconds,
                stop_reason=stop_reason,
                on_progress=on_progress,
            )
        finally:
            heartbeat_done.set()
            heartbeat.join(timeout=self.heartbeat_interval + 5)

        self._commit(claim, outcome)

    def _heartbeat_loop(
        self, claim: Claim, stop: dict[str, str | None], done: threading.Event
    ) -> None:
        last_ok = time.monotonic()
        while not done.wait(self.heartbeat_interval):
            try:
                with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
                    status = queue.heartbeat(conn, claim, self.lease_seconds)
                last_ok = time.monotonic()
                if status == "cancel_requested":
                    stop["reason"] = stop["reason"] or "cancel"
            except StaleLeaseError:
                stop["reason"] = stop["reason"] or "lost"
                return
            except SQLAlchemyError:
                # Cannot prove ownership past the lease: stop working.
                if time.monotonic() - last_ok > self.lease_seconds:
                    stop["reason"] = stop["reason"] or "lost"
                    return

    def _commit(self, claim: Claim, outcome: RunOutcome) -> None:
        usage = Usage(
            outcome=outcome.kind,
            duration_ms=outcome.duration_ms,
            cpu_user_ms=outcome.cpu_user_ms,
            cpu_system_ms=outcome.cpu_system_ms,
            peak_memory_bytes=outcome.peak_memory_bytes,
            resources_null_reason=outcome.resources_null_reason,
        )
        process_info: dict[str, Any] = {
            "pid": outcome.pid,
            "process_tree_killed": outcome.tree_killed,
            "surviving_processes": outcome.survivors,
            "process_count": outcome.process_count,
        }

        if outcome.kind == "lost":
            # Another owner has the job (or ownership cannot be proven).
            raise StaleLeaseError()

        if outcome.kind == "cancel":
            usage.outcome = "cancelled"
            with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
                queue.finish_cancelled(conn, claim, usage, process_info)
            return

        if outcome.kind == "result":
            problem = self._validate_result(outcome.result)
            if problem is None:
                usage.outcome = "succeeded"
                try:
                    with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
                        queue.complete(conn, claim, outcome.result, usage)
                    return
                except StaleLeaseError:
                    # Either ownership is gone, or cancellation arrived just
                    # before the commit. Cancellation wins; a lost lease makes
                    # this second guarded write fail too.
                    usage.outcome = "cancelled"
                    with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
                        queue.finish_cancelled(
                            conn, claim, usage,
                            {**process_info, "reason": "cancel_requested_before_commit"},
                        )
                    return
            outcome.error = {"code": problem, "retryable": False}

        error = outcome.error or {"code": "handler_crashed", "retryable": True}
        if outcome.kind == "shutdown":
            error = {"code": "worker_shutdown", "retryable": True}
        usage.outcome = "failed"
        delay = 0.0 if outcome.kind == "shutdown" else min(
            MAX_RETRY_DELAY_SECONDS,
            self.settings.job_retry_base_seconds * (2 ** (claim.attempt - 1)),
        )
        with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
            status = queue.fail_attempt(
                conn,
                claim,
                error=error,
                retryable=bool(error.get("retryable")),
                retry_delay_seconds=delay,
                usage=usage,
            )
        logger.info("job %s attempt %s -> %s (%s)", claim.job_id, claim.attempt, status, error["code"])

    @staticmethod
    def _validate_result(result: dict[str, Any] | None) -> str | None:
        """Never trust handler output blindly."""
        if not isinstance(result, dict):
            return "invalid_result"
        if result.get("schema_version") != SCHEMA_VERSION:
            return "unexpected_schema_version"
        for key in ("brand", "validation", "completeness", "profile_hash"):
            if key not in result:
                return "invalid_result"
        return None


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    from glowlabs.db.schema_check import require_compatible

    require_compatible(settings, role="worker")
    worker = Worker(settings)

    def request_stop(signum, _frame) -> None:
        logger.info("signal %s received, stopping", signum)
        worker.shutdown.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, request_stop)
    worker.run_forever()


if __name__ == "__main__":
    main()
