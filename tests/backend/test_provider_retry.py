"""F2-01: retry policy (``retry_plan``) and the retry sequences of the fake
provider (acceptance cases 6, 8, 9, 10), end to end with a real worker."""

import pytest
from sqlalchemy import text

from conftest import job_row, scalar, wait_for
from glowlabs.jobs import queue
from glowlabs.worker.main import MAX_HONORED_RETRY_AFTER_SECONDS, MAX_RETRY_DELAY_SECONDS, Worker, retry_plan
from provider_helpers import (
    CASES, assert_shape, audit_actions, expected_output, run_to_terminal, script, submit_ok, usage_rows,
)

# --- retry_plan -----------------------------------------------------------------------


def test_limits_are_the_documented_ones():
    assert (MAX_RETRY_DELAY_SECONDS, MAX_HONORED_RETRY_AFTER_SECONDS) == (300.0, 3600.0)


def test_without_retry_after_the_delay_is_the_capped_backoff():
    assert retry_plan(2.0, 1, {}) == (2.0, None)
    assert retry_plan(2.0, 3, {}) == (8.0, None)
    assert retry_plan(2.0, 9, {}) == (300.0, None)  # 512 capped
    assert retry_plan(2.0, 20, {"retry_after_seconds": None}) == (300.0, None)


def test_retry_after_below_the_backoff_does_not_shorten_it():
    assert retry_plan(2.0, 3, {"retry_after_seconds": 1.0}) == (8.0, None)
    assert retry_plan(2.0, 1, {"retry_after_seconds": 0.0}) == (2.0, None)


def test_retry_after_between_backoff_and_cap_is_used():
    assert retry_plan(2.0, 1, {"retry_after_seconds": 100.0}) == (100.0, None)
    assert retry_plan(2.0, 1, {"retry_after_seconds": 300.0}) == (300.0, None)


def test_retry_after_above_the_cap_is_never_shortened():
    assert retry_plan(2.0, 1, {"retry_after_seconds": 600.0}) == (600.0, None)
    assert retry_plan(2.0, 9, {"retry_after_seconds": 301.0}) == (301.0, None)  # backoff capped at 300


def test_retry_after_at_the_limit_is_honoured_above_it_ends_the_sequence():
    assert retry_plan(2.0, 1, {"retry_after_seconds": 3600.0}) == (3600.0, None)
    assert retry_plan(2.0, 1, {"retry_after_seconds": 3601.0}) == (0.0, "retry_after_exceeds_limit")
    assert retry_plan(2.0, 1, {"retry_after_seconds": 3600.5}) == (0.0, "retry_after_exceeds_limit")


def test_unreadable_retry_after_ends_the_sequence():
    assert retry_plan(2.0, 1, {"retry_after_invalid": True}) == (0.0, "retry_after_invalid")
    # Even next to a (stale) readable value: the minimum cannot be known.
    assert retry_plan(2.0, 1, {"retry_after_invalid": True, "retry_after_seconds": 1.0})[1] == "retry_after_invalid"


# --- worker-level retry_after ---------------------------------------------------------


def _rate_limited(value: str) -> str:
    return '{"type": "error", "code": "rate_limited", "retryable": true, "retry_after_seconds": %s}' % value


def _claim_nothing(worker_engine) -> bool:
    with worker_engine.begin() as conn:
        return queue.claim_next(conn, "early-bird", 30) is None


def test_a_provider_minimum_above_the_cap_is_waited_in_full(
    palice, ids, provider_settings, worker_engine, owner_engine, tmp_path
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok"})
    worker = Worker(provider_settings, worker_engine, handler_command=script(tmp_path, [_rate_limited("600")], exit_code=1))
    assert worker.run_once()
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["error"]["code"], job["error"]["retryable"]) == ("retry_wait", "rate_limited", True)
    wait = scalar(owner_engine, "SELECT extract(epoch FROM run_after - clock_timestamp()) FROM jobs WHERE id = :j",
                  j=job_id)
    assert 595 <= float(wait) <= 600.5  # the cap (300 s) did not shorten it
    (scheduled,) = [a for a in audit_actions(owner_engine, job_id) if a["action"] == "job.retry_scheduled"]
    assert scheduled["data"]["retry_delay_seconds"] == 600
    # Not claimable earlier, by anyone.
    assert _claim_nothing(worker_engine)
    assert worker.run_once() is False
    assert job_row(owner_engine, job_id)["attempt"] == 1
    (usage,) = usage_rows(owner_engine, job_id)
    assert usage["tokens_null_reason"] == "attempt_did_not_complete"


def test_a_provider_minimum_above_the_limit_ends_the_sequence(
    palice, ids, provider_settings, worker_engine, owner_engine, tmp_path
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok"})
    worker = Worker(provider_settings, worker_engine, handler_command=script(tmp_path, [_rate_limited("7200")], exit_code=1))
    assert worker.run_once()
    job = job_row(owner_engine, job_id)
    assert job["status"] == "failed" and job["attempt"] == 1 and job["finished_at"] is not None
    assert job["error"] == {"code": "rate_limited", "retryable": False, "provider": "fake",
                            "retry_after_seconds": 7200.0, "retry_terminated": "retry_after_exceeds_limit"}
    assert [a["action"] for a in audit_actions(owner_engine, job_id)][-1] == "job.failed"
    assert worker.run_once() is False and _claim_nothing(worker_engine)
    assert len(usage_rows(owner_engine, job_id)) == 1


HUGE = "1" + "0" * 400  # a valid JSON integer far beyond what a float can hold


def test_retry_plan_never_converts_before_checking():
    assert retry_plan(2.0, 1, {"retry_after_too_large": True}) == (0.0, "retry_after_exceeds_limit")
    assert retry_plan(2.0, 1, {"retry_after_seconds": int(HUGE)}) == (0.0, "retry_after_exceeds_limit")
    assert retry_plan(2.0, 1, {"retry_after_seconds": float("inf")}) == (0.0, "retry_after_exceeds_limit")
    assert retry_plan(2.0, 1, {"retry_after_seconds": float("nan")}) == (0.0, "retry_after_invalid")
    assert retry_plan(2.0, 1, {"retry_after_seconds": -1}) == (0.0, "retry_after_invalid")
    assert retry_plan(2.0, 1, {"retry_after_seconds": "9"}) == (0.0, "retry_after_invalid")
    # Valid minimums are still honoured in full, integer or float.
    assert retry_plan(2.0, 1, {"retry_after_seconds": 600}) == (600.0, None)
    assert retry_plan(2.0, 1, {"retry_after_seconds": 3600}) == (3600.0, None)


@pytest.mark.parametrize("value", [HUGE, "1000000001", "1e300", "-" + HUGE])
def test_an_oversized_provider_minimum_ends_the_sequence_cleanly(
    value, palice, ids, provider_settings, worker_engine, owner_engine, tmp_path
):
    """Codex review of 2207eb3: an oversized JSON integer raised OverflowError
    in the runner. Through the handler protocol, with a real handler process."""
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok"})
    worker = Worker(provider_settings, worker_engine, handler_command=script(tmp_path, [_rate_limited(value)], exit_code=1))
    assert worker.run_once()  # no exception escapes the worker
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["attempt"]) == ("failed", 1) and job["finished_at"] is not None
    reason = "retry_after_invalid" if value.startswith("-") else "retry_after_exceeds_limit"
    assert job["error"] == {"code": "rate_limited", "retryable": False, "provider": "fake",
                            ("retry_after_invalid" if value.startswith("-") else "retry_after_too_large"): True,
                            "retry_terminated": reason}
    assert job["lease_owner"] is None
    assert [a["action"] for a in audit_actions(owner_engine, job_id)][-1] == "job.failed"
    (usage,) = usage_rows(owner_engine, job_id)
    assert (usage["outcome"], usage["tokens_null_reason"]) == ("failed", "attempt_did_not_complete")
    assert worker.run_once() is False and _claim_nothing(worker_engine)


@pytest.mark.parametrize("value", ['"soon"', "-3", "true"])
def test_an_unreadable_provider_minimum_ends_the_sequence(
    value, palice, ids, provider_settings, worker_engine, owner_engine, tmp_path
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok"})
    worker = Worker(provider_settings, worker_engine, handler_command=script(tmp_path, [_rate_limited(value)], exit_code=1))
    assert worker.run_once()
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["attempt"]) == ("failed", 1)
    assert job["error"]["code"] == "rate_limited" and job["error"]["retryable"] is False
    assert job["error"]["retry_terminated"] == "retry_after_invalid"
    assert "retry_after_seconds" not in job["error"]
    assert worker.run_once() is False


def test_the_limit_is_inclusive_end_to_end(
    palice, ids, provider_settings, worker_engine, owner_engine, tmp_path
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok"})
    worker = Worker(provider_settings, worker_engine, handler_command=script(tmp_path, [_rate_limited("3600")], exit_code=1))
    assert worker.run_once()
    assert job_row(owner_engine, job_id)["status"] == "retry_wait"


# --- retry sequences of the fake (cases 6, 8, 9, 10) --------------------------------


def test_case_6_timeout_retries_then_dead_letters(
    palice, ids, provider_settings, worker_engine, owner_engine
):
    case = CASES[6]
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], case["input"])
    worker = Worker(provider_settings, worker_engine)
    statuses = []
    for _ in range(3):
        wait_for(worker.run_once, timeout=20)
        statuses.append(job_row(owner_engine, job_id)["status"])
    assert statuses == case["attempt_statuses"] == ["retry_wait", "retry_wait", "dead_letter"]
    job = job_row(owner_engine, job_id)
    assert (job["attempt"], job["error"]["code"], job["error"]["retryable"]) == (3, "provider_timeout", True)
    rows = usage_rows(owner_engine, job_id)
    assert [r["attempt"] for r in rows] == [1, 2, 3] and {r["outcome"] for r in rows} == {"failed"}
    for row, expected in zip(rows, case["usage"]):
        assert row["provider"] == expected["provider"] and row["model"] is None
        assert_shape(row, expected["shape"])
        assert row["usage_source"] == "worker_measured"
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0
    assert worker.run_once() is False


def test_case_8_rate_limited_twice_then_ok(palice, ids, provider_settings, worker_engine, owner_engine):
    case = CASES[8]
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], case["input"])
    worker = Worker(provider_settings, worker_engine)
    statuses = []
    for _ in range(3):
        wait_for(worker.run_once, timeout=20)
        statuses.append(job_row(owner_engine, job_id)["status"])
    assert statuses == case["attempt_statuses"] == ["retry_wait", "retry_wait", "succeeded"]
    scheduled = [a for a in audit_actions(owner_engine, job_id) if a["action"] == "job.retry_scheduled"]
    assert len(scheduled) == 2
    assert all(a["data"]["retry_delay_seconds"] >= case["retry_delay_seconds_at_least"] for a in scheduled)
    assert all(a["data"]["error_code"] == "rate_limited" for a in scheduled)
    job = job_row(owner_engine, job_id)
    assert job["attempt"] == 3
    rows = usage_rows(owner_engine, job_id)
    assert [(r["attempt"], r["outcome"]) for r in rows] == [(1, "failed"), (2, "failed"), (3, "succeeded")]
    assert_shape(rows[0], "attempt_did_not_complete")
    assert_shape(rows[1], "attempt_did_not_complete")
    assert_shape(rows[2], "reported")
    assert rows[2]["model"] == "fake-deterministic-1"
    result = scalar(owner_engine, "SELECT result FROM job_results")
    assert result == expected_output()


def test_case_8_the_retry_is_not_called_before_the_provider_minimum(
    palice, ids, provider_settings, worker_engine, owner_engine
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {
        "fake_behavior": "rate_limited", "fake_fail_attempts": 1, "fake_retry_after_seconds": 2})
    worker = Worker(provider_settings, worker_engine)
    assert worker.run_once()
    assert job_row(owner_engine, job_id)["status"] == "retry_wait"
    assert worker.run_once() is False  # the 0.05 s local backoff alone would already have passed


def test_case_9_rate_limited_never_exceeds_max_attempts(
    palice, ids, provider_settings, worker_engine, owner_engine
):
    case = CASES[9]
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], case["input"])
    job = run_to_terminal(Worker(provider_settings, worker_engine), owner_engine, job_id)
    assert (job["status"], job["attempt"], job["error"]["code"]) == ("dead_letter", 3, "rate_limited")
    assert job["error"]["retryable"] is True and "retry_terminated" not in job["error"]
    assert len(usage_rows(owner_engine, job_id)) == 3
    worker = Worker(provider_settings, worker_engine)
    assert worker.run_once() is False and job_row(owner_engine, job_id)["attempt"] == 3


def test_case_10_unavailable_retries_then_dead_letters(
    palice, ids, provider_settings, worker_engine, owner_engine
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], CASES[10]["input"])
    worker = Worker(provider_settings, worker_engine)
    wait_for(worker.run_once, timeout=20)
    assert job_row(owner_engine, job_id)["status"] == "retry_wait"
    job = run_to_terminal(worker, owner_engine, job_id)
    assert (job["status"], job["attempt"], job["error"]["code"]) == ("dead_letter", 3, "provider_unavailable")
    assert [a["action"] for a in audit_actions(owner_engine, job_id)].count("job.retry_scheduled") == 2
