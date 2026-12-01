"""F2-01 S1/S2: job input validation, idempotency with input, request_hash
compatibility and the unchanged usage rows of the snapshot kind."""

import uuid

import pytest

from conftest import handler_command, job_row, scalar, submit, submit_summary
from glowlabs.domain.snapshot import SCHEMA_VERSION, sha256_hex
from glowlabs.worker.main import Worker
from provider_helpers import FIXTURES, usage_rows

DEFAULTS = FIXTURES["defaults"]["input"]
INVALID = FIXTURES["invalid_inputs"]


def post(client, org, body, key=None):
    return client.post(f"/api/v1/orgs/{org}/jobs", json=body,
                       headers={"Idempotency-Key": key or uuid.uuid4().hex})


@pytest.mark.parametrize("entry", INVALID, ids=[e["why"][:40] for e in INVALID])
def test_every_invalid_input_of_the_fixture_is_refused_and_queues_nothing(entry, palice, ids, owner_engine):
    body = {"kind": entry.get("kind", "structured_summary"), "brand_id": str(ids["brand_a"]), "input": entry["input"]}
    response = post(palice, ids["org_a"], body)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 0


def test_a_snapshot_job_takes_no_input_and_says_why(palice, ids):
    body = {"kind": "brand_snapshot", "brand_id": str(ids["brand_a"]), "input": {"fake_behavior": "ok"}}
    response = post(palice, ids["org_a"], body)
    assert response.status_code == 422
    assert response.json()["error"]["details"] == [{"field": "input", "code": "not_allowed_for_kind"}]


@pytest.mark.parametrize("snapshot_input", [None, {}])
def test_a_snapshot_job_accepts_absent_or_empty_input(snapshot_input, palice, ids, owner_engine):
    body = {"kind": "brand_snapshot", "brand_id": str(ids["brand_a"])}
    if snapshot_input is not None:
        body["input"] = snapshot_input
    response = post(palice, ids["org_a"], body)
    assert response.status_code == 201
    assert palice.get(f"/api/v1/orgs/{ids['org_a']}/jobs/{response.json()['id']}").json()["input"] == {}
    assert scalar(owner_engine, "SELECT input::text FROM jobs") == "{}"


def test_a_snapshot_job_with_an_unknown_input_field_is_refused(palice, ids):
    body = {"kind": "brand_snapshot", "brand_id": str(ids["brand_a"]), "input": {"x": 1}}
    assert post(palice, ids["org_a"], body).status_code == 422


def test_a_summary_job_without_input_is_missing_input(palice, ids, owner_engine):
    response = submit_summary(palice, ids["org_a"], ids["brand_a"], None)
    assert response.status_code == 422
    assert response.json()["error"]["details"] == [{"field": "input", "code": "missing"}]
    assert submit_summary(palice, ids["org_a"], ids["brand_a"], {}).status_code == 422
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 0


@pytest.mark.parametrize("bad", [
    {"fake_behavior": "ok", "fake_fail_attempts": 10}, {"fake_behavior": "ok", "fake_fail_attempts": -1},
    {"fake_behavior": "ok", "fake_retry_after_seconds": 601}, {"fake_behavior": "ok", "deadline_seconds": 61},
    {"fake_behavior": "ok", "requested_model": "m" * 121}, {"fake_behavior": "ok", "fake_report_model": "maybe"},
    {"fake_behavior": "ok", "deadline_seconds": 1.5}, {"fake_behavior": None},
])
def test_out_of_range_input_is_refused(bad, palice, ids):
    assert submit_summary(palice, ids["org_a"], ids["brand_a"], bad).status_code == 422


def test_boundary_values_are_accepted_and_defaults_are_filled(palice, ids):
    org = ids["org_a"]
    edge = {"fake_behavior": "rate_limited", "fake_fail_attempts": 9, "fake_retry_after_seconds": 600,
            "requested_model": "m" * 120, "deadline_seconds": 60}
    created = submit_summary(palice, org, ids["brand_a"], edge)
    assert created.status_code == 201
    assert palice.get(f"/api/v1/orgs/{org}/jobs/{created.json()['id']}").json()["input"] == {**DEFAULTS, **edge}
    minimal = submit_summary(palice, org, ids["brand_a"], {"fake_behavior": "ok"}).json()["id"]
    assert palice.get(f"/api/v1/orgs/{org}/jobs/{minimal}").json()["input"] == {**DEFAULTS, "fake_behavior": "ok"}


def test_idempotent_replay_with_the_same_input_and_conflict_with_another(palice, ids, owner_engine):
    org, brand = ids["org_a"], ids["brand_a"]
    first = submit_summary(palice, org, brand, {"fake_behavior": "ok"}, "same-key-0001")
    again = submit_summary(palice, org, brand, {"fake_behavior": "ok"}, "same-key-0001")
    explicit = submit_summary(palice, org, brand, {"fake_behavior": "ok", "deadline_seconds": 5}, "same-key-0001")
    assert (first.status_code, again.status_code, explicit.status_code) == (201, 200, 200)
    assert first.json()["id"] == again.json()["id"] == explicit.json()["id"]
    assert again.json()["idempotent_replay"] is True

    other = submit_summary(palice, org, brand, {"fake_behavior": "ok", "requested_model": "x"}, "same-key-0001")
    assert other.status_code == 409 and other.json()["error"]["code"] == "idempotency_key_reused"
    other_brand = submit_summary(palice, org, ids["brands"]["nido-yoga"], {"fake_behavior": "ok"}, "same-key-0001")
    assert other_brand.status_code == 409
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 1


def test_request_hashes(palice, ids, owner_engine):
    org, brand = ids["org_a"], ids["brand_a"]
    snapshot = submit(palice, org, brand).json()["id"]
    assert job_row(owner_engine, snapshot)["request_hash"] == sha256_hex(
        {"kind": "brand_snapshot", "brand_id": str(brand), "schema_version": SCHEMA_VERSION})
    with_empty = post(palice, org, {"kind": "brand_snapshot", "brand_id": str(brand), "input": {}}, "snapshot-key-2").json()["id"]
    assert job_row(owner_engine, with_empty)["request_hash"] == job_row(owner_engine, snapshot)["request_hash"]

    summary = submit_summary(palice, org, brand, {"fake_behavior": "ok"}).json()["id"]
    assert job_row(owner_engine, summary)["request_hash"] == sha256_hex({
        "kind": "structured_summary", "brand_id": str(brand), "schema_version": "structured_summary.v1",
        "input": {**DEFAULTS, "fake_behavior": "ok"}})


def test_snapshot_usage_rows_are_unchanged(palice, alice, ids, settings, provider_settings, worker_engine, owner_engine):
    """The snapshot kind writes exactly the row it always wrote, whichever
    settings the worker has (provider or not), on success and on failure."""
    org = ids["org_a"]
    ok_id = submit(alice, org, ids["brand_a"]).json()["id"]
    assert Worker(provider_settings, worker_engine).run_once()
    bad_id = submit(alice, org, ids["brand_a"]).json()["id"]
    assert Worker(settings, worker_engine, handler_command=handler_command("crash_handler.py")).run_once()
    (ok,) = usage_rows(owner_engine, ok_id)
    (bad,) = usage_rows(owner_engine, bad_id)
    assert (ok["outcome"], bad["outcome"]) == ("succeeded", "failed")
    for row in (ok, bad):
        assert row["usage_source"] == "worker_measured"
        assert row["tokens_null_reason"] == "no_ai_invocation"
        assert row["cost_null_reason"] == "local_compute_not_metered"
        for column in ("provider", "requested_model", "model", "input_tokens", "output_tokens",
                       "cost_amount", "cost_currency", "cost_kind"):
            assert row[column] is None, column
    api = alice.get(f"/api/v1/orgs/{org}/jobs/{ok_id}/usage").json()["items"][0]
    assert api["requested_model"] is None and api["model"] is None and api["provider"] is None


def test_a_viewer_cannot_submit_a_summary_job(client_for, ids, owner_engine, provider_app):
    from conftest import ApiClient

    viewer = ApiClient(provider_app, "viewer@aurora.test")
    assert submit_summary(viewer, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok"}).status_code == 403
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 0
