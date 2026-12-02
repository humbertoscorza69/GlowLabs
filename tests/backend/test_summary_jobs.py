"""F2-01 acceptance cases 1-5, 7, 11-15: the ``structured_summary`` job kind
through the API with a real worker and the real handler process."""

import json
import logging
import threading

import psutil
import pytest

from conftest import handler_command, job_row, scalar, submit, submit_summary, wait_for
from glowlabs.domain.snapshot import sha256_hex
from glowlabs.worker.main import Worker
from provider_helpers import (
    CASES, FIXTURES, assert_shape, audit_actions, expected_output, run_to_terminal, submit_ok, table_text,
    usage_rows,
)

DEFAULTS = FIXTURES["defaults"]["input"]


def run_one(provider_settings, worker_engine, **overrides) -> Worker:
    worker = Worker(provider_settings.model_copy(update=overrides), worker_engine)
    assert worker.run_once()
    return worker


def api(org, path):
    return f"/api/v1/orgs/{org}/jobs/{path}"


def test_fixture_brand_matches_the_seed(palice, ids):
    brand = palice.get(f"/api/v1/orgs/{ids['org_a']}/brands/{ids['brand_a']}").json()
    fixture = FIXTURES["brand_fixture"]
    assert (brand["name"], brand["slug"], brand["industry"]) == (fixture["name"], fixture["slug"], fixture["industry"])


def test_case_1_ok(palice, ids, provider_settings, worker_engine, owner_engine):
    org = ids["org_a"]
    job_id = submit_ok(palice, org, ids["brand_a"], CASES[1]["input"])
    run_one(provider_settings, worker_engine)

    job = palice.get(api(org, job_id)).json()
    assert (job["kind"], job["status"], job["attempt"], job["error"]) == ("structured_summary", "succeeded", 1, None)
    assert job["input"] == {**DEFAULTS, "fake_behavior": "ok"}
    assert job["schema_version"] == "structured_summary.v1"

    result = palice.get(api(org, f"{job_id}/result")).json()
    assert CASES[1]["job"]["result"] == "expected_output_for_brand_fixture"
    assert result["result"] == expected_output() and result["schema_version"] == "structured_summary.v1"
    assert result["result_hash"] == sha256_hex(result["result"]) and result["attempt"] == 1
    assert scalar(owner_engine, "SELECT schema_version FROM job_results WHERE job_id = :j", j=job_id) == "structured_summary.v1"
    assert scalar(owner_engine, "SELECT result FROM job_results WHERE job_id = :j", j=job_id) == expected_output()

    (usage,) = palice.get(api(org, f"{job_id}/usage")).json()["items"]
    expected = CASES[1]["usage"][0]
    assert (usage["provider"], usage["requested_model"], usage["model"], usage["outcome"]) == (
        expected["provider"], None, "fake-deterministic-1", "succeeded")
    assert_shape(usage, "reported")
    assert usage["duration_ms"] > 0 and usage["cpu_user_ms"] is not None and usage["peak_memory_bytes"] > 0
    assert usage["cost_amount"] is None and usage["tokens_null_reason"] is None
    actions = [e["action"] for e in audit_actions(owner_engine, job_id)]
    assert actions == ["job.submitted", "job.claimed", "job.succeeded"]


def test_case_2_same_input_same_result_hash(palice, ids, provider_settings, worker_engine, owner_engine):
    org = ids["org_a"]
    first = submit_ok(palice, org, ids["brand_a"], CASES[2]["input"], key="key-one-aaaa")
    second = submit_ok(palice, org, ids["brand_a"], CASES[2]["input"], key="key-two-bbbb")
    assert first != second
    worker = Worker(provider_settings, worker_engine)
    assert worker.run_once() and worker.run_once()
    r1, r2 = (palice.get(api(org, f"{j}/result")).json() for j in (first, second))
    assert r1["result_hash"] == r2["result_hash"] and r1["result"] == r2["result"]
    assert json.dumps(r1["result"], sort_keys=True) == json.dumps(r2["result"], sort_keys=True)


def test_case_3_usage_unavailable_is_null_with_reasons_never_zero(
    palice, ids, provider_settings, worker_engine, owner_engine
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], CASES[3]["input"])
    run_one(provider_settings, worker_engine)
    job = job_row(owner_engine, job_id)
    assert job["status"] == "succeeded"
    assert scalar(owner_engine, "SELECT result FROM job_results") == expected_output()
    (row,) = usage_rows(owner_engine, job_id)
    assert_shape(row, "not_reported")
    assert row["model"] == "fake-deterministic-1" and row["outcome"] == "succeeded"
    for column in ("input_tokens", "output_tokens", "cost_amount", "cost_currency", "cost_kind"):
        assert row[column] is None, column  # in particular never 0
    (api_row,) = palice.get(api(ids["org_a"], f"{job_id}/usage")).json()["items"]
    assert api_row["input_tokens"] is None and api_row["output_tokens"] is None and api_row["cost_amount"] is None


@pytest.mark.parametrize("case,leaked", [(4, ["Sure! Here is", "title: "]), (5, ["not allowed", "extra"])])
def test_cases_4_and_5_rejected_output_is_never_stored_or_logged(
    case, leaked, palice, ids, provider_settings, worker_engine, owner_engine, caplog
):
    org = ids["org_a"]
    caplog.set_level(logging.DEBUG)
    job_id = submit_ok(palice, org, ids["brand_a"], CASES[case]["input"])
    run_one(provider_settings, worker_engine)
    expected = CASES[case]["job"]
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["attempt"]) == (expected["status"], expected["attempts"])
    assert job["error"] == {"code": "invalid_output", "retryable": False, "provider": "fake"}
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0
    assert palice.get(api(org, f"{job_id}/result")).status_code == 404

    (row,) = usage_rows(owner_engine, job_id)
    assert (row["outcome"], row["provider"], row["model"]) == ("failed", "fake", "fake-deterministic-1")
    assert_shape(row, "not_reported")

    everything = "\n".join([
        table_text(owner_engine, job_id), caplog.text,
        palice.get(api(org, job_id)).text, palice.get(api(org, f"{job_id}/events")).text,
        palice.get(api(org, f"{job_id}/usage")).text,
    ])
    for fragment in leaked:
        assert fragment not in everything, fragment
    # Not retried afterwards.
    assert Worker(provider_settings, worker_engine).run_once() is False


def test_case_7_auth_required_fails_at_once_without_detail(
    palice, ids, provider_settings, worker_engine, owner_engine
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], CASES[7]["input"])
    run_one(provider_settings, worker_engine)
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["attempt"], job["error"]) == (
        "failed", 1, {"code": "auth_required", "retryable": False, "provider": "fake"})
    (row,) = usage_rows(owner_engine, job_id)
    assert row["outcome"] == "failed" and row["model"] is None
    assert_shape(row, "attempt_did_not_complete")
    text = json.dumps([job["error"], [a["data"] for a in audit_actions(owner_engine, job_id) if a["action"] == "job.failed"]]).lower()
    for word in ("token", "password", "credential", "secret"):
        assert word not in text, word


def _start_hanging_job(palice, ids, provider_settings, worker_engine, owner_engine, job_input, **overrides):
    org = ids["org_a"]
    job_id = submit_ok(palice, org, ids["brand_a"], job_input)
    worker = Worker(provider_settings.model_copy(update=overrides), worker_engine,
                    lease_seconds=3, heartbeat_interval=0.2)
    thread = threading.Thread(target=worker.run_once, daemon=True)
    thread.start()
    wait_for(lambda: job_row(owner_engine, job_id)["progress"] == 10)  # the provider call began
    return job_id, thread


def test_case_11_cancelling_a_hanging_provider_call(palice, ids, provider_settings, worker_engine, owner_engine):
    org = ids["org_a"]
    job_id, thread = _start_hanging_job(
        palice, ids, provider_settings, worker_engine, owner_engine,
        {**CASES[11]["input"], "requested_model": "wanted-1"})
    assert palice.post(api(org, f"{job_id}/cancel")).json()["status"] == "cancel_requested"
    thread.join(timeout=20)
    assert not thread.is_alive()

    assert job_row(owner_engine, job_id)["status"] == "cancelled"
    (cancelled,) = [e for e in audit_actions(owner_engine, job_id) if e["action"] == "job.cancelled"]
    assert cancelled["data"]["process_tree_killed"] is True and cancelled["data"]["surviving_processes"] == 0
    assert not psutil.pid_exists(cancelled["data"]["pid"])
    (row,) = usage_rows(owner_engine, job_id)
    assert (row["outcome"], row["provider"], row["requested_model"], row["model"]) == ("cancelled", "fake", "wanted-1", None)
    assert row["duration_ms"] > 0
    assert_shape(row, "attempt_did_not_complete")
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0
    assert Worker(provider_settings, worker_engine).run_once() is False  # never picked up again


def test_case_12_attempt_timeout_backstop(palice, ids, provider_settings, worker_engine, owner_engine):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], CASES[12]["input"])
    settings = provider_settings.model_copy(update=CASES[12]["worker_setting"])
    assert Worker(settings, worker_engine).run_once()
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["error"]["code"], job["error"]["retryable"]) == ("retry_wait", "attempt_timeout", True)
    (row,) = usage_rows(owner_engine, job_id)
    assert (row["outcome"], row["provider"], row["model"], row["usage_source"]) == ("failed", "fake", None, "worker_measured")
    assert_shape(row, "attempt_did_not_complete")
    assert row["duration_ms"] >= 1500


@pytest.mark.parametrize("index", range(5))
def test_case_13_requested_and_reported_models_are_independent(
    index, palice, ids, provider_settings, worker_engine, owner_engine
):
    org = ids["org_a"]
    variant = CASES[13]["variants"][index]
    job_id = submit_ok(palice, org, ids["brand_a"], variant["input"])
    run_one(provider_settings, worker_engine)
    job = palice.get(api(org, job_id)).json()
    assert job["input"].get("requested_model") == variant["requested_model"]
    assert job["status"] == ("failed" if variant["input"]["fake_behavior"] == "auth_required" else "succeeded")
    (usage,) = palice.get(api(org, f"{job_id}/usage")).json()["items"]
    assert (usage["requested_model"], usage["model"]) == (variant["requested_model"], variant["model"])
    (row,) = usage_rows(owner_engine, job_id)
    assert (row["requested_model"], row["model"]) == (variant["requested_model"], variant["model"])
    listed = palice.get(f"/api/v1/orgs/{org}/usage-events").json()["items"]
    assert [(u["requested_model"], u["model"]) for u in listed] == [(variant["requested_model"], variant["model"])]


def test_case_14_tenant_scope_in_the_api(palice, pbob, ids, provider_settings, worker_engine, owner_engine):
    org_a, org_b = ids["org_a"], ids["org_b"]
    job_id = submit_ok(palice, org_a, ids["brand_a"], {"fake_behavior": "ok", "requested_model": "secret-ish-1"})
    run_one(provider_settings, worker_engine)
    for org in (org_a, org_b):
        for suffix in ("", "/result", "/events", "/usage"):
            response = pbob.get(api(org, job_id + suffix))
            assert response.status_code == 404, (org, suffix)
            assert "secret-ish-1" not in response.text
    assert pbob.get(f"/api/v1/orgs/{org_b}/jobs").json()["items"] == []
    assert pbob.get(f"/api/v1/orgs/{org_b}/usage-events").json()["items"] == []
    assert pbob.post(api(org_a, f"{job_id}/cancel")).status_code == 404

    before = scalar(owner_engine, "SELECT count(*) FROM jobs")
    for org in (org_a, org_b):
        response = submit_summary(pbob, org, ids["brand_a"], {"fake_behavior": "ok"})
        assert response.status_code == 404, response.text
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == before


def test_case_14_task_document_holds_only_the_tenants_data(
    palice, pbob, ids, provider_settings, worker_engine, monkeypatch, tmp_path
):
    monkeypatch.setenv("GLOWLABS_SOME_SECRET_FOR_TEST", "must-not-reach-the-handler")
    submit_ok(pbob, ids["org_b"], ids["brand_b"], {"fake_behavior": "ok"})  # a second tenant's job exists
    dump = tmp_path / "dump.json"
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok", "requested_model": "m-1"})
    # Tenant A's job is claimed first only if it is older; run until A's is done.
    worker = Worker(provider_settings, worker_engine, handler_command=handler_command("dump_task_handler.py", dump))
    while not dump.exists() or json.loads(dump.read_text())["task"]["job_id"] != job_id:
        assert worker.run_once()
    dumped = json.loads(dump.read_text())
    task, env = dumped["task"], dumped["env"]

    assert task["job_id"] == job_id and task["kind"] == "structured_summary" and task["attempt"] == 1
    assert task["provider"] == "fake"
    assert task["input"] == {**DEFAULTS, "fake_behavior": "ok", "requested_model": "m-1"}
    assert task["brand"]["organization_id"] == str(ids["org_a"]) and task["brand"]["id"] == str(ids["brand_a"])
    assert task["brand"]["name"] == "Café Lumen"
    raw = json.dumps(task)
    for foreign in (str(ids["org_b"]), str(ids["brand_b"]), "Fjord"):
        assert foreign not in raw, foreign
    assert not [name for name in env if name.upper().startswith("GLOWLABS_")]
    assert "GLOWLABS_SOME_SECRET_FOR_TEST" not in env


def test_case_15_provider_not_configured_at_submission(alice, ids, owner_engine, settings, worker_engine):
    org = ids["org_a"]
    response = submit_summary(alice, org, ids["brand_a"], CASES[15]["input"])
    assert response.status_code == CASES[15]["expect"]["http_status"] == 409
    assert response.json()["error"]["code"] == "provider_not_configured"
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 0
    assert scalar(owner_engine, "SELECT count(*) FROM audit_events WHERE action = 'job.submitted'") == 0
    # Also without input: the input check comes first, a missing input is still the caller's error.
    assert submit_summary(alice, org, ids["brand_a"], None).status_code == 422

    snapshot = submit(alice, org, ids["brand_a"])
    assert snapshot.status_code == 201
    assert Worker(settings, worker_engine).run_once()
    assert job_row(owner_engine, snapshot.json()["id"])["status"] == "succeeded"


def test_case_15_accepted_while_configured_run_by_a_worker_without_a_provider(
    palice, ids, settings, worker_engine, owner_engine
):
    job_id = submit_ok(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok", "requested_model": "r-9"})
    assert settings.ai_provider is None
    assert Worker(settings, worker_engine).run_once()
    job = job_row(owner_engine, job_id)
    assert (job["status"], job["attempt"], job["error"]) == (
        "failed", 1, {"code": "provider_not_configured", "retryable": False})
    (row,) = usage_rows(owner_engine, job_id)
    assert (row["outcome"], row["provider"], row["requested_model"], row["model"]) == ("failed", None, "r-9", None)
    assert_shape(row, "attempt_did_not_complete")
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0
