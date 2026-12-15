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
from glowlabs.conversations import effects as conversation_effects
from glowlabs.domain import brief, conversation, instagram_history, instagram_sync, summary
from glowlabs.instagram import store as instagram_store
from glowlabs.worker import history_worker
from glowlabs.domain.snapshot import SCHEMA_VERSION
from glowlabs.jobs import queue
from glowlabs.jobs.queue import Claim, StaleLeaseError, Usage
from glowlabs.worker.runner import RunOutcome, run_handler

logger = logging.getLogger("glowlabs.worker")

DEFAULT_HANDLER = [sys.executable, "-X", "utf8", "-m", "glowlabs.worker.handler_main"]
MAX_RETRY_DELAY_SECONDS = 300.0
# The longest minimum wait a provider may ask for and still be retried. A
# longer (or unreadable) one ends the retry sequence: see ``retry_plan``.
MAX_HONORED_RETRY_AFTER_SECONDS = 3600.0
ATTEMPT_DID_NOT_COMPLETE = "attempt_did_not_complete"
BUDGET_SWEEP_SECONDS = 60.0
# Errors that describe the provider's answer. They are stored with the
# provider's name, so a reader can tell a simulated failure of the fake from
# a real one that needs action.
PROVIDER_ERROR_CODES = frozenset({
    "auth_required", "rate_limited", "provider_timeout", "provider_unavailable", "invalid_output",
})

_BRAND_FIELDS = (
    "id, organization_id, version, name, slug, industry, description, audience,"
    " primary_locale, website_url, instagram_handle"
)


def retry_plan(base_seconds: float, attempt: int, error: dict[str, Any]) -> tuple[float, str | None]:
    """``(delay, terminated)`` for a retryable failure.

    The local backoff is exponential and capped. A provider's minimum wait
    (``retry_after_seconds``) is never shortened, cap or no cap: the delay is
    the larger of the two. When that minimum is longer than this worker is
    willing to keep a job waiting, or cannot be read, the retry sequence ends
    (``terminated`` names why) instead of calling early."""
    backoff = min(MAX_RETRY_DELAY_SECONDS, base_seconds * (2 ** (attempt - 1)))
    if error.get("retry_after_invalid"):
        return 0.0, "retry_after_invalid"
    if error.get("retry_after_too_large"):
        return 0.0, "retry_after_exceeds_limit"
    retry_after = error.get("retry_after_seconds")
    if retry_after is None:
        return backoff, None
    if isinstance(retry_after, bool) or not isinstance(retry_after, (int, float)) or retry_after != retry_after:
        return 0.0, "retry_after_invalid"  # defensive: the runner already checked
    # Compared before any conversion: an integer of any size compares safely.
    if retry_after < 0:
        return 0.0, "retry_after_invalid"
    if retry_after > MAX_HONORED_RETRY_AFTER_SECONDS:
        return 0.0, "retry_after_exceeds_limit"
    return max(backoff, float(retry_after)), None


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
        # Which stored token each running Instagram attempt read (by job).
        self._token_refs: dict[uuid.UUID, str] = {}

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
            job = conn.execute(
                text("SELECT kind, input FROM jobs WHERE id = :job"), {"job": claim.job_id}
            ).mappings().one()
        kind, job_input = job["kind"], dict(job["input"] or {})
        # Provider facts of this attempt's usage row, known before anything runs.
        provider = self.settings.ai_provider if kind in queue.PROVIDER_KINDS else None
        base: dict[str, Any] = {}
        if kind in queue.PROVIDER_KINDS:
            base = {
                "provider": provider,
                "requested_model": job_input.get("requested_model"),
                "tokens_null_reason": ATTEMPT_DID_NOT_COMPLETE,
                "cost_null_reason": ATTEMPT_DID_NOT_COMPLETE,
            }

        if brand is None:
            with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
                queue.fail_attempt(
                    conn,
                    claim,
                    error={"code": "brand_not_found", "retryable": False},
                    retryable=False,
                    retry_delay_seconds=0,
                    usage=Usage(outcome="failed", duration_ms=0,
                                resources_null_reason="handler_not_started", **base),
                )
            return
        if kind in queue.PROVIDER_KINDS and provider is None:
            # Accepted while a provider was configured, run by a worker without one.
            with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
                queue.fail_attempt(
                    conn,
                    claim,
                    error={"code": "provider_not_configured", "retryable": False},
                    retryable=False,
                    retry_delay_seconds=0,
                    usage=Usage(outcome="failed", duration_ms=0,
                                resources_null_reason="handler_not_started", **base),
                )
            return

        task = {
            "job_id": str(claim.job_id),
            "kind": kind,
            "schema_version": queue.SCHEMA_VERSIONS.get(kind, SCHEMA_VERSION),
            "brand": {k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in brand.items()},
            "step_delay_ms": self.settings.snapshot_step_delay_ms,
        }
        if kind in queue.PROVIDER_KINDS:
            # The handler has no configuration of its own: everything it may
            # use travels in this document, and all of it belongs to this tenant.
            task.update(attempt=claim.attempt, provider=provider, input=job_input)
        elif kind == conversation.KIND:
            task.update(input=job_input)
        elif kind == instagram_sync.KIND:
            try:
                with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
                    # Decrypted here, handed to the handler on its standard
                    # input, and kept nowhere else.
                    meta = instagram_store.load_for_sync(conn, job_input=job_input, settings=self.settings)
                self._token_refs[claim.job_id] = meta.pop("token_ref")
                task.update(meta=meta)
            except instagram_store.NotSyncable as exc:
                with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
                    queue.fail_attempt(
                        conn, claim, error={"code": exc.code, "retryable": False},
                        retryable=False, retry_delay_seconds=0,
                        usage=Usage(outcome="failed", duration_ms=0,
                                    resources_null_reason="handler_not_started"),
                    )
                    instagram_store.record_failure(
                        conn, org_id=claim.organization_id, job_id=claim.job_id, error_code=exc.code)
                return
        sink: history_worker.PageSink | None = None
        if kind == instagram_history.KIND:
            prepared = history_worker.prepare(self.engine, self.settings, claim, job_input)
            if prepared is None:
                return
            self._token_refs[claim.job_id] = prepared.meta.pop("token_ref")
            task.update(meta=prepared.meta, history=prepared.history)
            sink = history_worker.PageSink(self.engine, claim, ig_user_id=prepared.meta["ig_user_id"],
                                           remaining=prepared.history["remaining"])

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

        timeout = (self.settings.instagram_history_attempt_timeout_seconds if sink is not None
                   else self.settings.job_attempt_timeout_seconds)
        try:
            outcome = run_handler(
                self.handler_command,
                task,
                timeout_seconds=timeout,
                stop_reason=stop_reason,
                on_progress=on_progress,
                on_message=(lambda message: sink.on_message(message, stop)) if sink is not None else None,
            )
        finally:
            heartbeat_done.set()
            heartbeat.join(timeout=self.heartbeat_interval + 5)
        if sink is not None:
            outcome = sink.settle(outcome)

        self._commit(claim, outcome, kind, base)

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

    def _commit(
        self,
        claim: Claim,
        outcome: RunOutcome,
        kind: str = "brand_snapshot",
        base: dict[str, Any] | None = None,
    ) -> None:
        provider_facts = dict(base or {})
        if kind in queue.PROVIDER_KINDS and outcome.usage is not None:
            # The provider answered: record what it reported, as it reported it.
            reported = dict(outcome.usage)
            provider_facts["model"] = reported.pop("reported_model")
            provider_facts.update(reported)
        usage = Usage(
            outcome=outcome.kind,
            duration_ms=outcome.duration_ms,
            cpu_user_ms=outcome.cpu_user_ms,
            cpu_system_ms=outcome.cpu_system_ms,
            peak_memory_bytes=outcome.peak_memory_bytes,
            resources_null_reason=outcome.resources_null_reason,
            **provider_facts,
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

        history = kind == instagram_history.KIND
        token_ref = self._token_refs.pop(claim.job_id, None)
        if outcome.kind == "cancel":
            usage.outcome = "cancelled"
            with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
                queue.finish_cancelled(conn, claim, usage, process_info)
                if history:
                    history_worker.record_end(conn, claim, "cancelled", None)
            return

        if outcome.kind == "result":
            problem = self._validate_result(outcome.result, kind)
            if kind in queue.PROVIDER_KINDS and outcome.usage is None:
                problem = "invalid_result"  # a provider result always states its usage
            if problem is None:
                usage.outcome = "succeeded"
                try:
                    with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
                        queue.complete(
                            conn, claim, outcome.result, usage, queue.SCHEMA_VERSIONS[kind]
                        )
                        if kind == conversation.KIND:
                            # Same transaction as the result: the lead, the
                            # reply intent and the handoff exist exactly when
                            # the job succeeded.
                            conversation_effects.apply(
                                conn, org_id=claim.organization_id, job_id=claim.job_id,
                                result=outcome.result,
                            )
                        elif kind == instagram_sync.KIND:
                            instagram_store.apply_sync(
                                conn, org_id=claim.organization_id, job_id=claim.job_id,
                                result=outcome.result,
                            )
                        elif history:
                            history_worker.history_store.finish(
                                conn, org_id=claim.organization_id, job_id=claim.job_id,
                                result=outcome.result,
                            )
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
                        if history:
                            history_worker.record_end(conn, claim, "cancelled", None)
                    return
                except LookupError:
                    # The result names records this job does not own. The
                    # transaction rolled back: nothing of it was stored.
                    problem = "invalid_result"
            outcome.error = {"code": problem, "retryable": False}

        error = outcome.error or {"code": "handler_crashed", "retryable": True}
        if outcome.kind == "shutdown":
            error = {"code": "worker_shutdown", "retryable": True}
        if provider_facts.get("provider") and error.get("code") in PROVIDER_ERROR_CODES:
            error = {**error, "provider": provider_facts["provider"]}
        usage.outcome = "failed"
        delay = 0.0
        if outcome.kind != "shutdown" and error.get("retryable"):
            delay, terminated = retry_plan(self.settings.job_retry_base_seconds, claim.attempt, error)
            if terminated:
                # Calling again before the provider's minimum is not an option,
                # and neither is waiting that long: the sequence ends here.
                error = {**error, "retryable": False, "retry_terminated": terminated}
        with tenant_tx(self.engine, org_id=claim.organization_id) as conn:
            status = queue.fail_attempt(
                conn,
                claim,
                error=error,
                retryable=bool(error.get("retryable")),
                retry_delay_seconds=delay,
                usage=usage,
            )
            if kind == instagram_sync.KIND and status in ("failed", "dead_letter"):
                instagram_store.record_failure(
                    conn, org_id=claim.organization_id, job_id=claim.job_id,
                    error_code=str(error.get("code")), token_ref=token_ref,
                )
            if history:
                history_worker.record_end(conn, claim, status, str(error.get("code")), token_ref)
        logger.info("job %s attempt %s -> %s (%s)", claim.job_id, claim.attempt, status, error["code"])

    @staticmethod
    def _validate_result(result: dict[str, Any] | None, kind: str = "brand_snapshot") -> str | None:
        """Never trust handler output blindly."""
        if not isinstance(result, dict):
            return "invalid_result"
        if kind == summary.KIND:
            return "invalid_result" if summary.output_problem(result) else None
        if kind == brief.KIND:
            return brief.result_problem(result)
        if kind == conversation.KIND:
            return conversation.result_problem(result)
        if kind == instagram_sync.KIND:
            return instagram_sync.result_problem(result)
        if kind == instagram_history.KIND:
            return instagram_history.result_problem(result)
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
