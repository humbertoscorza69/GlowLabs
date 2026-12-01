"""F2-01 S3: the handler protocol (``usage`` line, ``retry_after_seconds``) as
the runner parses it, and what the worker records from it. Scripted test
handlers stand in for the provider handler."""

import copy

import psutil
import pytest

from conftest import HANDLERS, handler_command, job_row, scalar, wait_for
from glowlabs.worker.main import Worker
from glowlabs.worker.runner import parse_usage, run_handler
from provider_helpers import (
    assert_shape, result_line, run_to_terminal, script, submit_ok, usage_line, usage_rows,
)

TASK = {"job_id": "x", "kind": "structured_summary"}


def run(command, **kwargs):
    defaults = dict(timeout_seconds=20, stop_reason=lambda: None, on_progress=lambda *_: None)
    return run_handler(command, TASK, **{**defaults, **kwargs})


# --- parse_usage -----------------------------------------------------------------------


def test_parse_usage_accepts_the_fakes_shapes():
    usage = parse_usage(usage_line()["usage"])
    assert usage["input_tokens"] == 42 and usage["reported_model"] == "fake-deterministic-1"
    unknown = parse_usage(usage_line(usage_source="not_reported", input_tokens=None, output_tokens=None,
                                     tokens_null_reason="provider_did_not_report",
                                     cost_null_reason="provider_did_not_report", reported_model=None)["usage"])
    assert unknown["input_tokens"] is None and unknown["reported_model"] is None
    full = parse_usage(usage_line(cost_amount="0.0125", cost_currency="EUR", cost_kind="actual",
                                  cost_null_reason=None)["usage"])
    assert full["cost_amount"] == "0.0125"
    zero = parse_usage(usage_line(input_tokens=0, output_tokens=0)["usage"])
    assert zero["input_tokens"] == 0  # a reported zero stays a zero


@pytest.mark.parametrize("override", [
    {"input_tokens": -1},
    {"output_tokens": True},
    {"input_tokens": 1.5},
    {"input_tokens": None, "output_tokens": None, "tokens_null_reason": None},
    {"input_tokens": None},  # one count unknown, no reason
    {"cost_null_reason": None},  # unknown cost without a reason
    {"cost_amount": "1.0", "cost_null_reason": None},  # partial cost
    {"cost_amount": "1.0", "cost_currency": "EUR", "cost_kind": "bogus", "cost_null_reason": None},
    {"cost_amount": "-1", "cost_currency": "EUR", "cost_kind": "actual", "cost_null_reason": None},
    {"cost_amount": "abc", "cost_currency": "EUR", "cost_kind": "actual", "cost_null_reason": None},
    {"cost_amount": "1", "cost_currency": "EURO", "cost_kind": "actual", "cost_null_reason": None},
    {"usage_source": "worker_measured"},
    {"usage_source": None},
    {"reported_model": ""},
    {"reported_model": "m" * 121},
    {"surprise": 1},
])
def test_parse_usage_rejects_malformed_documents(override):
    assert parse_usage(usage_line(**override)["usage"]) is None


@pytest.mark.parametrize("raw", [None, [], "x", 3])
def test_parse_usage_rejects_non_objects(raw):
    assert parse_usage(raw) is None


# --- the runner -------------------------------------------------------------------------


def test_usage_then_result_is_kept(tmp_path):
    outcome = run(script(tmp_path, [{"type": "progress", "percent": 10}, usage_line(), result_line()]))
    assert outcome.kind == "result" and outcome.usage["output_tokens"] == 17


def test_a_second_usage_line_is_an_invalid_result_and_nothing_is_kept(tmp_path):
    outcome = run(script(tmp_path, [usage_line(), usage_line(), result_line()]))
    assert outcome.kind == "error" and outcome.error == {"code": "invalid_result", "retryable": False}
    assert outcome.usage is None and outcome.result is None


@pytest.mark.parametrize("bad", [
    usage_line(input_tokens=-5), usage_line(input_tokens=None, output_tokens=None, tokens_null_reason=None),
    usage_line(cost_amount="1", cost_null_reason=None), usage_line(unknown_key=1),
    {"type": "usage", "usage": "nope"}, {"type": "usage"},
])
def test_a_malformed_usage_line_is_an_invalid_result(tmp_path, bad):
    outcome = run(script(tmp_path, [bad, result_line()]))
    assert outcome.kind == "error" and outcome.error == {"code": "invalid_result", "retryable": False}
    assert outcome.usage is None and outcome.result is None


def test_usage_then_error_keeps_the_usage(tmp_path):
    error = {"type": "error", "code": "invalid_output", "retryable": False}
    outcome = run(script(tmp_path, [usage_line(), error], exit_code=1))
    assert outcome.kind == "error" and outcome.error["code"] == "invalid_output"
    assert outcome.usage["input_tokens"] == 42


def test_retry_after_seconds_is_carried_on_the_error(tmp_path):
    error = {"type": "error", "code": "rate_limited", "retryable": True, "retry_after_seconds": 7}
    outcome = run(script(tmp_path, [error], exit_code=1))
    assert outcome.error == {"code": "rate_limited", "retryable": True, "retry_after_seconds": 7.0}
    plain = run(script(tmp_path, [{"type": "error", "code": "x", "retryable": True}], exit_code=1))
    assert "retry_after_seconds" not in plain.error and "retry_after_invalid" not in plain.error


@pytest.mark.parametrize("value", ['"soon"', "-1", "true", "NaN", "Infinity", "null", "[1]"])
def test_unreadable_retry_after_is_flagged_not_dropped(tmp_path, value):
    line = '{"type": "error", "code": "rate_limited", "retryable": true, "retry_after_seconds": %s}' % value
    outcome = run(script(tmp_path, [line], exit_code=1))
    assert outcome.error["retry_after_invalid"] is True
    assert "retry_after_seconds" not in outcome.error


def test_a_usage_line_survives_timeout_and_cancel(tmp_path):
    lines = [usage_line(), {"type": "progress", "percent": 50, "stage": "provider_call"}]
    timed_out = run(script(tmp_path, lines, sleep=30), timeout_seconds=1.5)
    assert timed_out.kind == "timeout" and timed_out.error["code"] == "attempt_timeout"
    assert timed_out.usage["input_tokens"] == 42 and timed_out.result is None

    seen = []
    cancelled = run(script(tmp_path, lines, sleep=30, name="b.json"), on_progress=lambda *a: seen.append(a),
                    stop_reason=lambda: "cancel" if seen else None)
    assert cancelled.kind == "cancel" and cancelled.usage["output_tokens"] == 17 and cancelled.tree_killed


# --- the worker -------------------------------------------------------------------------


def worker_for(provider_settings, worker_engine, command, **overrides) -> Worker:
    return Worker(provider_settings.model_copy(update=overrides), worker_engine, handler_command=command)


def test_a_provider_result_without_usage_is_an_invalid_result(
    palice, ids, provider_settings, worker_engine, owner_engine, tmp_path
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok"})
    worker = worker_for(provider_settings, worker_engine, script(tmp_path, [result_line()]))
    assert worker.run_once()
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["error"]) == ("failed", {"code": "invalid_result", "retryable": False})
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0
    (row,) = usage_rows(owner_engine, job_id)
    assert row["outcome"] == "failed" and row["model"] is None and row["input_tokens"] is None
    assert row["tokens_null_reason"] == "attempt_did_not_complete"


def test_a_malformed_usage_line_fails_the_attempt_and_is_not_recorded(
    palice, ids, provider_settings, worker_engine, owner_engine, tmp_path
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok"})
    worker = worker_for(provider_settings, worker_engine,
                        script(tmp_path, [usage_line(input_tokens=-9), result_line()]))
    assert worker.run_once()
    assert job_row(owner_engine, job_id)["error"]["code"] == "invalid_result"
    (row,) = usage_rows(owner_engine, job_id)
    assert row["input_tokens"] is None and row["tokens_null_reason"] == "attempt_did_not_complete"


def test_usage_line_is_recorded_in_the_row_with_the_requested_model(
    palice, ids, provider_settings, worker_engine, owner_engine, tmp_path
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"],
                       {"fake_behavior": "ok", "requested_model": "wanted-1"})
    worker = worker_for(provider_settings, worker_engine,
                        script(tmp_path, [usage_line(reported_model="other-2"), result_line()]))
    assert worker.run_once()
    assert job_row(owner_engine, job_id)["status"] == "succeeded"
    (row,) = usage_rows(owner_engine, job_id)
    assert (row["requested_model"], row["model"], row["provider"]) == ("wanted-1", "other-2", "fake")
    assert_shape(row, "reported")


def test_usage_then_invalid_output_keeps_the_usage_in_the_row(
    palice, ids, provider_settings, worker_engine, owner_engine, tmp_path
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok"})
    error = {"type": "error", "code": "invalid_output", "retryable": False}
    worker = worker_for(provider_settings, worker_engine, script(tmp_path, [usage_line(), error], exit_code=1))
    assert worker.run_once()
    assert job_row(owner_engine, job_id)["error"]["code"] == "invalid_output"
    (row,) = usage_rows(owner_engine, job_id)
    assert (row["outcome"], row["input_tokens"], row["model"]) == ("failed", 42, "fake-deterministic-1")


def test_a_crashed_handler_gets_the_worker_written_row(
    palice, ids, provider_settings, worker_engine, owner_engine
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok", "requested_model": "r-1"})
    worker = worker_for(provider_settings, worker_engine, handler_command("crash_handler.py"))
    assert worker.run_once()
    assert job_row(owner_engine, job_id)["status"] == "retry_wait"
    (row,) = usage_rows(owner_engine, job_id)
    assert (row["provider"], row["requested_model"], row["model"]) == ("fake", "r-1", None)
    assert row["usage_source"] == "worker_measured"
    assert row["input_tokens"] is None and row["output_tokens"] is None
    assert row["tokens_null_reason"] == row["cost_null_reason"] == "attempt_did_not_complete"
    assert row["cost_amount"] is None and row["cost_currency"] is None and row["cost_kind"] is None


def test_a_usage_line_already_sent_is_kept_when_the_attempt_times_out(
    palice, ids, provider_settings, worker_engine, owner_engine, tmp_path
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok"})
    command = script(tmp_path, [usage_line(), {"type": "progress", "percent": 50}], sleep=60)
    worker = worker_for(provider_settings, worker_engine, command, job_attempt_timeout_seconds=1)
    assert worker.run_once()
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["error"]["code"]) == ("retry_wait", "attempt_timeout")
    (row,) = usage_rows(owner_engine, job_id)
    assert row["outcome"] == "failed" and row["input_tokens"] == 42 and row["model"] == "fake-deterministic-1"
    assert row["usage_source"] == "provider_reported" and row["tokens_null_reason"] is None


def test_a_usage_line_already_sent_is_kept_when_the_attempt_is_cancelled(
    palice, ids, provider_settings, worker_engine, owner_engine, tmp_path
):
    org = ids["org_a"]
    job_id = submit_ok(palice, org, ids["brand_a"], {"fake_behavior": "ok"})
    command = script(tmp_path, [usage_line(), {"type": "progress", "percent": 50}], sleep=60)
    worker = Worker(provider_settings, worker_engine, handler_command=command, lease_seconds=3,
                    heartbeat_interval=0.2)
    import threading

    thread = threading.Thread(target=worker.run_once, daemon=True)
    thread.start()
    wait_for(lambda: job_row(owner_engine, job_id)["progress"] == 50)
    assert palice.post(f"/api/v1/orgs/{org}/jobs/{job_id}/cancel").json()["status"] == "cancel_requested"
    thread.join(timeout=20)
    assert not thread.is_alive() and job_row(owner_engine, job_id)["status"] == "cancelled"
    (row,) = usage_rows(owner_engine, job_id)
    assert row["outcome"] == "cancelled" and row["input_tokens"] == 42 and row["model"] == "fake-deterministic-1"
