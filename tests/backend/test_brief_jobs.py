"""The ``evidence_brief`` job kind through the API with a real worker and the
real handler process, plus the handler's rejection of bad provider answers."""

import json
import uuid

import pytest

from conftest import ApiClient, job_row, scalar, submit, submit_summary
from glowlabs.domain.synthetic_evidence import DEFAULT_SET, evidence_set
from glowlabs.providers.base import ProviderResult, ProviderUsage
from glowlabs.worker import brief_handler
from glowlabs.worker.main import Worker
from provider_helpers import audit_actions, run_to_terminal, usage_rows

BOOKINGS_GOAL = {
    "name": "Saturday tasting bookings",
    "goal_type": "sales",
    "metric": "custom",
    "metric_label": "Tasting bookings per month",
    "data_source": "manual",
    "unit": "count",
    "baseline_value": "12",
    "target_value": "20",
    "starts_on": "2027-01-01",
    "due_on": "2027-03-31",
}


def jobs_url(org, suffix=""):
    return f"/api/v1/orgs/{org}/jobs{suffix}"


def make_goal(client, ids, org="org_a", brand="brand_a", **overrides) -> dict:
    response = client.post(f"/api/v1/orgs/{ids[org]}/brands/{ids[brand]}/goals", json={**BOOKINGS_GOAL, **overrides})
    assert response.status_code == 201, response.text
    return response.json()


def post_brief(client, org, brand_id, goal_id, key=None, **extra):
    body = {"kind": "evidence_brief", "brand_id": str(brand_id), **extra}
    if goal_id is not None:
        body["goal_id"] = str(goal_id)
    return client.post(jobs_url(org), json=body, headers={"Idempotency-Key": key or uuid.uuid4().hex})


def error_code(response) -> str:
    return response.json()["error"]["code"]


def detail_codes(response) -> set[tuple[str, str]]:
    return {(d["field"], d["code"]) for d in response.json()["error"]["details"]}


@pytest.fixture
def done(palice, ids, provider_settings, worker_engine):
    """A succeeded brief job of tenant A: ``(job_id, goal)``."""
    goal = make_goal(palice, ids)
    response = post_brief(palice, ids["org_a"], ids["brand_a"], goal["id"])
    assert response.status_code == 201, response.text
    job_id = response.json()["id"]
    assert Worker(provider_settings, worker_engine).run_once()
    return job_id, goal


# --- the happy path ----------------------------------------------------------------


def test_a_brief_is_created_run_and_reopened(palice, ids, done, owner_engine):
    org = ids["org_a"]
    job_id, goal = done
    job = palice.get(jobs_url(org, f"/{job_id}")).json()
    assert (job["kind"], job["status"], job["attempt"], job["error"]) == ("evidence_brief", "succeeded", 1, None)
    assert job["schema_version"] == "evidence_brief.v1"
    assert job["input"]["goal_id"] == goal["id"] and job["input"]["evidence_set"] == DEFAULT_SET
    assert job["input"]["goal"]["name"] == goal["name"] and job["input"]["goal"]["id"] == goal["id"]

    document = palice.get(jobs_url(org, f"/{job_id}/result")).json()
    assert document["schema_version"] == "evidence_brief.v1"
    result = document["result"]
    assert result["synthetic"] is True and result["generator"] == "fake"
    assert (result["goal"]["id"], result["goal"]["name"], result["goal"]["target_value"]) == (
        goal["id"], goal["name"], goal["target_value"])
    assert result["goal"]["target_value"] == "20.0000"
    assert result["brand"]["id"] == str(ids["brand_a"])
    assert [o["id"] for o in result["evidence"]["observations"]] == [f"obs-{n}" for n in range(1, 7)]
    assert result["evidence"] == evidence_set(DEFAULT_SET)
    assert result["analysis"]["hypotheses"] and all(h["label"] == "HYPOTHESIS" for h in result["analysis"]["hypotheses"])
    brief = result["brief"]
    assert brief["hook"] and len(brief["beats"]) >= 3 and brief["suggested_shots"] and brief["cta"]
    assert brief["evaluation"]["primary"]["goal_id"] == goal["id"]
    assert brief["evaluation"]["primary"]["metric"] == "Tasting bookings per month"

    # Reopening returns the very same document.
    assert palice.get(jobs_url(org, f"/{job_id}/result")).json() == document

    (usage,) = palice.get(jobs_url(org, f"/{job_id}/usage")).json()["items"]
    assert (usage["provider"], usage["model"], usage["outcome"]) == ("fake", "fake-deterministic-1", "succeeded")
    assert (usage["input_tokens"], usage["output_tokens"]) == (42, 17)
    assert usage["cost_amount"] is None and usage["cost_null_reason"] == "not_applicable_subscription"
    assert len(usage_rows(owner_engine, job_id)) == 1
    assert [e["action"] for e in audit_actions(owner_engine, job_id)] == ["job.submitted", "job.claimed", "job.succeeded"]
    events = palice.get(jobs_url(org, f"/{job_id}/events")).json()["items"]
    assert [e["action"] for e in events] == ["job.submitted", "job.claimed", "job.succeeded"]


def test_the_list_can_be_filtered_by_kind(palice, ids, done, provider_settings, worker_engine):
    org = ids["org_a"]
    job_id, _ = done
    assert submit(palice, org, ids["brand_a"]).status_code == 201
    assert submit_summary(palice, org, ids["brand_a"], {"fake_behavior": "ok"}).status_code == 201
    everything = palice.get(jobs_url(org, f"?brand_id={ids['brand_a']}")).json()["items"]
    assert {j["kind"] for j in everything} == {"brand_snapshot", "structured_summary", "evidence_brief"}
    only = palice.get(jobs_url(org, f"?kind=evidence_brief&brand_id={ids['brand_a']}")).json()["items"]
    assert [j["id"] for j in only] == [job_id]
    assert [j["kind"] for j in palice.get(jobs_url(org, "?kind=brand_snapshot")).json()["items"]] == ["brand_snapshot"]
    assert palice.get(jobs_url(org, "?kind=nonsense")).status_code == 422


def test_editing_the_goal_afterwards_does_not_change_the_stored_brief(palice, ids, done):
    org = ids["org_a"]
    job_id, goal = done
    before = palice.get(jobs_url(org, f"/{job_id}/result")).json()
    changed = palice.patch(f"/api/v1/orgs/{org}/brands/{ids['brand_a']}/goals/{goal['id']}",
                           json={"version": goal["version"], "name": "Renamed", "target_value": "99"})
    assert changed.status_code == 200, changed.text
    after = palice.get(jobs_url(org, f"/{job_id}/result")).json()
    assert after == before
    assert after["result"]["goal"]["name"] == goal["name"] and after["result"]["goal"]["target_value"] == "20.0000"
    assert palice.get(jobs_url(org, f"/{job_id}")).json()["input"]["goal"]["name"] == goal["name"]


def test_an_engagement_goal_gets_an_engagement_brief(palice, ids, provider_settings, worker_engine):
    goal = make_goal(palice, ids, name="Better engagement", goal_type="engagement", metric="engagement_rate",
                     metric_label=None, data_source="instagram_insights", unit="percent",
                     baseline_value="2", target_value="4")
    job_id = post_brief(palice, ids["org_a"], ids["brand_a"], goal["id"]).json()["id"]
    assert Worker(provider_settings, worker_engine).run_once()
    result = palice.get(jobs_url(ids["org_a"], f"/{job_id}/result")).json()["result"]
    assert result["brief"]["evaluation"]["primary"]["metric"] == "engagement rate"


def test_the_same_idempotency_key_makes_one_job(palice, ids, owner_engine):
    goal = make_goal(palice, ids)
    first = post_brief(palice, ids["org_a"], ids["brand_a"], goal["id"], key="brief-key-0001")
    second = post_brief(palice, ids["org_a"], ids["brand_a"], goal["id"], key="brief-key-0001")
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["idempotent_replay"] is False and second.json()["idempotent_replay"] is True
    assert first.json()["id"] == second.json()["id"]
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 1


# --- tenant isolation -------------------------------------------------------------


def test_another_tenant_sees_and_uses_nothing(palice, pbob, ids, done, owner_engine):
    org_a, org_b = ids["org_a"], ids["org_b"]
    job_id, goal = done
    before = scalar(owner_engine, "SELECT count(*) FROM jobs")

    assert post_brief(pbob, org_a, ids["brand_a"], goal["id"]).status_code == 404
    assert post_brief(pbob, org_b, ids["brand_a"], goal["id"]).status_code == 404
    own_brand = post_brief(pbob, org_b, ids["brand_b"], goal["id"])
    assert own_brand.status_code == 404 and error_code(own_brand) == "goal_not_found"
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == before

    for org in (org_a, org_b):
        for suffix in ("", "/result", "/events", "/usage"):
            response = pbob.get(jobs_url(org, f"/{job_id}{suffix}"))
            assert response.status_code == 404, (org, suffix)
            assert goal["name"] not in response.text
    assert pbob.get(jobs_url(org_b)).json()["items"] == []
    assert pbob.get(jobs_url(org_b, "?kind=evidence_brief")).json()["items"] == []


# --- request rules ----------------------------------------------------------------


def test_a_goal_of_another_brand_of_the_same_organization_is_not_found(palice, ids, owner_engine):
    other = make_goal(palice, ids, brand="brand_a")
    yoga = ids["brands"]["nido-yoga"]
    response = post_brief(palice, ids["org_a"], yoga, other["id"])
    assert response.status_code == 404 and error_code(response) == "goal_not_found"
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 0
    unknown = post_brief(palice, ids["org_a"], ids["brand_a"], uuid.uuid4())
    assert unknown.status_code == 404 and error_code(unknown) == "goal_not_found"
    no_brand = post_brief(palice, ids["org_a"], uuid.uuid4(), other["id"])
    assert no_brand.status_code == 404 and error_code(no_brand) == "brand_not_found"


def test_an_archived_goal_is_refused(palice, ids, owner_engine):
    goal = make_goal(palice, ids)
    archived = palice.post(f"/api/v1/orgs/{ids['org_a']}/brands/{ids['brand_a']}/goals/{goal['id']}/archive",
                           json={"version": goal["version"]})
    assert archived.status_code == 200
    response = post_brief(palice, ids["org_a"], ids["brand_a"], goal["id"])
    assert response.status_code == 409 and error_code(response) == "goal_archived"
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 0


def test_invalid_combinations_are_422(palice, ids, owner_engine):
    goal = make_goal(palice, ids)
    org, brand = ids["org_a"], ids["brand_a"]
    missing = post_brief(palice, org, brand, None)
    assert missing.status_code == 422 and ("goal_id", "missing") in detail_codes(missing)
    with_input = post_brief(palice, org, brand, goal["id"], input={"fake_behavior": "ok"})
    assert with_input.status_code == 422 and ("input", "not_allowed_for_kind") in detail_codes(with_input)
    for kind, extra in (("brand_snapshot", {}), ("structured_summary", {"input": {"fake_behavior": "ok"}})):
        response = palice.post(jobs_url(org), json={"kind": kind, "brand_id": str(brand), "goal_id": goal["id"], **extra},
                               headers={"Idempotency-Key": uuid.uuid4().hex})
        assert response.status_code == 422, kind
        assert ("goal_id", "not_allowed_for_kind") in detail_codes(response)
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 0


def test_a_viewer_cannot_create_but_can_read(palice, provider_app, ids, done):
    org = ids["org_a"]
    job_id, goal = done
    viewer = ApiClient(provider_app, "viewer@aurora.test")
    denied = post_brief(viewer, org, ids["brand_a"], goal["id"])
    assert denied.status_code == 403 and error_code(denied) == "forbidden"
    assert viewer.get(jobs_url(org, f"/{job_id}")).status_code == 200
    assert viewer.get(jobs_url(org, f"/{job_id}/result")).json()["schema_version"] == "evidence_brief.v1"
    assert [j["id"] for j in viewer.get(jobs_url(org, "?kind=evidence_brief")).json()["items"]] == [job_id]


def test_without_a_configured_provider_no_job_is_created(alice, ids, owner_engine):
    goal = make_goal(alice, ids)
    response = post_brief(alice, ids["org_a"], ids["brand_a"], goal["id"])
    assert response.status_code == 409 and error_code(response) == "provider_not_configured"
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 0
    assert scalar(owner_engine, "SELECT count(*) FROM audit_events WHERE action = 'job.submitted'") == 0


# --- the handler rejects bad provider answers -------------------------------------


def _task(goal: dict) -> dict:
    return {
        "provider": "fake", "job_id": str(uuid.uuid4()), "attempt": 1, "kind": "evidence_brief",
        "brand": {"id": str(uuid.uuid4()), "organization_id": str(uuid.uuid4()), "name": "Cafe Lumen",
                  "industry": "Specialty coffee"},
        "input": {"goal_id": goal["id"], "goal": goal, "evidence_set": DEFAULT_SET},
    }


class _StubProvider:
    name = "stub"

    def __init__(self, output):
        self.output = output

    def execute(self, task):
        usage = ProviderUsage("provider_reported", 1, 2, None, None, None, None, "not_applicable_subscription")
        return ProviderResult(self.output, "stub-1", usage)


def _run_handler(monkeypatch, goal, output) -> list[dict]:
    monkeypatch.setattr(brief_handler, "get_provider", lambda name: _StubProvider(output))
    lines: list[dict] = []
    brief_handler.run(_task(goal), lines.append)
    return lines


def _snapshot_of(goal) -> dict:
    from glowlabs.domain.brief import GOAL_SNAPSHOT_FIELDS
    return {k: (str(goal[k]) if k in ("baseline_value", "target_value", "starts_on", "due_on") and goal[k] is not None
                else goal[k]) for k in GOAL_SNAPSHOT_FIELDS}


@pytest.mark.parametrize("kind", ["unknown_observation", "not_json", "json_not_object"])
def test_an_invalid_provider_answer_ends_in_invalid_output_without_a_result(kind, palice, ids, monkeypatch):
    from glowlabs.domain.brief_template import draft_brief

    goal = _snapshot_of(make_goal(palice, ids))
    if kind == "unknown_observation":
        draft = draft_brief({"name": "Cafe Lumen", "industry": "x"}, goal)
        draft["analysis"]["observed"][0]["based_on"] = ["obs-99"]
        output = draft
    elif kind == "not_json":
        output = "Sure! Here is your brief: not JSON at all"
    else:
        output = json.dumps(["not", "an", "object"])
    lines = _run_handler(monkeypatch, goal, output)
    assert lines[-1] == {"type": "error", "code": "invalid_output", "retryable": False}
    assert not [line for line in lines if line["type"] == "result"]
    assert [line["type"] for line in lines].count("usage") == 1
    assert "Sure!" not in json.dumps(lines)


def test_a_valid_json_text_answer_is_accepted(palice, ids, monkeypatch):
    from glowlabs.domain.brief_template import draft_brief

    goal = _snapshot_of(make_goal(palice, ids))
    output = json.dumps(draft_brief({"name": "Cafe Lumen", "industry": "x"}, goal))
    lines = _run_handler(monkeypatch, goal, output)
    assert lines[-1]["type"] == "result" and lines[-1]["result"]["generator"] == "stub"


def test_a_bad_job_input_is_refused_by_the_handler(monkeypatch):
    monkeypatch.setattr(brief_handler, "get_provider", lambda name: _StubProvider({}))
    lines: list[dict] = []
    task = _task({"id": "g"})
    task["input"]["evidence_set"] = "unknown.v9"
    assert brief_handler.run(task, lines.append) == 2
    assert lines == [{"type": "error", "code": "invalid_job_input", "retryable": False}]


# --- provider name on provider errors ---------------------------------------------


def test_a_simulated_provider_failure_carries_the_provider_name(
    palice, ids, provider_settings, worker_engine, owner_engine
):
    job_id = submit_summary(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "auth_required"}).json()["id"]
    worker = Worker(provider_settings, worker_engine)
    job = run_to_terminal(worker, owner_engine, job_id)
    assert (job["status"], job["error"]) == ("failed", {"code": "auth_required", "retryable": False, "provider": "fake"})


def test_other_failures_do_not_carry_a_provider_name(palice, ids, settings, worker_engine, owner_engine):
    job_id = submit_summary(palice, ids["org_a"], ids["brand_a"], {"fake_behavior": "ok"}).json()["id"]
    assert Worker(settings, worker_engine).run_once()  # a worker with no provider configured
    assert job_row(owner_engine, job_id)["error"] == {"code": "provider_not_configured", "retryable": False}
