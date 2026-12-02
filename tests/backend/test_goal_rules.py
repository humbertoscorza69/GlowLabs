"""Goal rules published for the web form. The server stays authoritative: these
tests pin the published rules to ``goal_issues`` so the two cannot drift."""

from datetime import date
from decimal import Decimal

from glowlabs.domain.goals import (
    DATA_SOURCES,
    GOAL_TYPES,
    METRICS,
    UNITS,
    goal_issues,
    goal_rules,
)

RULES_URL = "/api/v1/goal-rules"


def _goal(**overrides):
    goal = {
        "name": "g", "goal_type": "other", "metric": "reach", "metric_label": "x",
        "data_source": "manual", "unit": "count", "currency": None, "direction": "increase",
        "baseline_value": Decimal("1"), "baseline_null_reason": None, "target_value": Decimal("2"),
        "starts_on": date(2027, 1, 1), "due_on": date(2027, 3, 1), "status": "active",
    }
    return {**goal, **overrides}


def _codes(goal) -> set[tuple[str, str]]:
    return {(i["field"], i["code"]) for i in goal_issues(goal)}


def test_endpoint_requires_a_session(app):
    from fastapi.testclient import TestClient

    assert TestClient(app).get(RULES_URL).status_code == 401


def test_endpoint_returns_the_rules_without_an_organization(alice):
    response = alice.get(RULES_URL)
    assert response.status_code == 200
    body = response.json()
    assert body == goal_rules()
    assert body["units_for_metric"]["engagement_rate"] == ["percent", "ratio"]
    assert body["units_for_metric"]["revenue"] == ["currency"]
    assert body["units_for_metric"]["reach"] == ["count"]
    assert body["units_for_metric"]["followers"] == ["count"]
    assert body["units_for_metric"]["custom"] == list(UNITS)
    assert set(body["units_for_metric"]) == set(METRICS)
    assert set(body["metrics_for_goal_type"]) == set(GOAL_TYPES)
    assert "instagram_insights" not in body["sources_for_metric"]["leads"]
    assert "instagram_insights" in body["sources_for_metric"]["reach"]


def test_unit_rules_agree_with_goal_issues_for_every_metric_and_unit():
    rules = goal_rules()["units_for_metric"]
    for metric in METRICS:
        for unit in UNITS:
            goal = _goal(metric=metric, unit=unit, currency="EUR" if unit == "currency" else None)
            rejected = ("unit", "unit_not_valid_for_metric") in _codes(goal)
            assert (unit in rules[metric]) == (not rejected), (metric, unit)
        assert rules[metric] == [u for u in UNITS if u in rules[metric]]  # UNITS order


def test_metric_rules_agree_with_goal_issues():
    rules = goal_rules()["metrics_for_goal_type"]
    for goal_type in GOAL_TYPES:
        for metric in METRICS:
            goal = _goal(goal_type=goal_type, metric=metric, unit="currency", currency="EUR")
            rejected = ("metric", "metric_not_valid_for_goal_type") in _codes(goal)
            assert (metric in rules[goal_type]) == (not rejected), (goal_type, metric)


def test_source_rules_agree_with_goal_issues():
    rules = goal_rules()["sources_for_metric"]
    for metric in METRICS:
        for source in DATA_SOURCES:
            goal = _goal(metric=metric, data_source=source, unit="currency", currency="EUR")
            rejected = ("data_source", "source_cannot_measure_metric") in _codes(goal)
            assert (source in rules[metric]) == (not rejected), (metric, source)


def _post(client, ids, **overrides):
    body = {
        "name": "Rules check", "goal_type": "engagement", "metric": "engagement_rate",
        "data_source": "instagram_insights", "unit": "percent", "baseline_value": "2.5",
        "target_value": "4", "starts_on": "2027-01-01", "due_on": "2027-03-31", **overrides,
    }
    return client.post(f"/api/v1/orgs/{ids['org_a']}/brands/{ids['brand_a']}/goals", json=body)


def test_engagement_rate_as_a_count_is_rejected_with_the_unit_code(alice, ids):
    response = _post(alice, ids, unit="count", baseline_value="100", target_value="150")
    assert response.status_code == 422
    assert {"field": "unit", "code": "unit_not_valid_for_metric"} in response.json()["error"]["details"]


def test_reach_as_money_is_rejected_by_the_server(alice, ids):
    """The owner's screenshot: Reach with Money and a currency. Refused whatever the form does."""
    response = _post(
        alice, ids, goal_type="awareness", metric="reach", unit="currency", currency="EUR",
        baseline_value="100", target_value="150",
    )
    assert response.status_code == 422
    assert {"field": "unit", "code": "unit_not_valid_for_metric"} in response.json()["error"]["details"]


def test_reach_as_a_number_is_accepted(alice, ids):
    response = _post(
        alice, ids, goal_type="awareness", metric="reach", unit="count",
        baseline_value="100", target_value="150",
    )
    assert response.status_code == 201
    assert response.json()["currency"] is None


def test_a_percentage_engagement_goal_is_accepted(alice, ids):
    assert _post(alice, ids).status_code == 201


def test_a_count_based_followers_goal_is_accepted(alice, ids):
    response = _post(
        alice, ids, goal_type="audience_growth", metric="followers", unit="count",
        baseline_value="1200", target_value="1500",
    )
    assert response.status_code == 201
