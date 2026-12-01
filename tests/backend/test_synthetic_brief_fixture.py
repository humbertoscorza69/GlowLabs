"""The synthetic evidence-to-brief example (docs/examples) keeps its promises:
it is marked synthetic, its goal is valid under the real goal rules, unknown
metrics carry a reason, and every statement points at evidence in the file.
No database is used."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from glowlabs.domain.goals import goal_issues

FIXTURE = Path(__file__).resolve().parents[2] / "docs" / "examples" / "synthetic-brief-v1.json"


@pytest.fixture(autouse=True)
def ids():
    """Override the database fixture of conftest: this module needs none."""
    return {}


@pytest.fixture(scope="module")
def doc() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_it_is_identifiable_as_synthetic(doc):
    assert doc["schema_version"] == "evidence_brief_fixture.v1"
    assert doc["synthetic"] is True and doc["brand"]["synthetic"] is True
    assert "SYNTHETIC" in doc["_comment"] and "not a trend report" in doc["_comment"]
    assert all("synthetic" in account["label"].lower() for account in doc["reference_accounts"])
    # No real address is presented as a source.
    assert all(o["source_url"] is None and o["source_url_null_reason"] for o in doc["observations"])


def test_the_goal_is_valid_under_the_real_goal_rules(doc):
    goal = dict(doc["goal"])
    goal.pop("evidence_source_note")
    goal["baseline_value"] = Decimal(goal["baseline_value"])
    goal["target_value"] = Decimal(goal["target_value"])
    goal["starts_on"] = date.fromisoformat(goal["starts_on"])
    goal["due_on"] = date.fromisoformat(goal["due_on"])
    assert goal_issues(goal) == []
    # Bookings are an outcome counted at its source, not an engagement metric.
    assert goal["metric"] == "custom" and goal["data_source"] != "instagram_insights"


def test_unknown_metrics_are_null_with_a_reason_never_zero(doc):
    for observation in doc["observations"]:
        reasons = observation["metric_null_reasons"]
        for name, value in observation["metrics"].items():
            assert value != 0, (observation["id"], name)
            assert (value is None) == (name in reasons), (observation["id"], name)
        relative = observation["relative_performance"]
        assert (relative["views_vs_account_median"] is None) == (relative["null_reason"] is not None)


def test_relative_performance_is_views_over_the_accounts_own_median(doc):
    medians = {a["ref"]: a for a in doc["reference_accounts"]}
    for observation in doc["observations"]:
        account = medians[observation["account"]]
        ratio = observation["relative_performance"]["views_vs_account_median"]
        if account["median_views"] is None:
            assert account["median_null_reason"] == "insufficient_sample" and ratio is None
        else:
            assert ratio == round(observation["metrics"]["views"] / account["median_views"], 1)
    # The most viewed Reel is the one that cannot be ranked: popularity is not performance.
    top = max(doc["observations"], key=lambda o: o["metrics"]["views"])
    assert top["relative_performance"]["views_vs_account_median"] is None


def test_every_statement_points_at_evidence_and_hypotheses_are_labelled(doc):
    analysis = doc["analysis"]
    observation_ids = {o["id"] for o in doc["observations"]}
    fact_ids = {f["id"] for f in analysis["observed"]}
    for fact in analysis["observed"]:
        assert fact["based_on"] and set(fact["based_on"]) <= observation_ids
    for hypothesis in analysis["hypotheses"]:
        assert hypothesis["label"] == "HYPOTHESIS"
        assert hypothesis["supported_by"] and set(hypothesis["supported_by"]) <= fact_ids
        assert hypothesis["why_it_may_be_wrong"]
    assert analysis["missing_evidence"] and analysis["not_claimed"]


def test_the_brief_is_complete_and_evaluated_against_the_goal(doc):
    brief = doc["brief"]
    assert brief["status"] == "draft_for_human_review"
    assert brief["from_insight"] in {h["id"] for h in doc["analysis"]["hypotheses"]}
    assert brief["hook"]["visual"] and brief["suggested_shots"] and brief["cta"]["spoken"]
    assert [beat["order"] for beat in brief["beats"]] == list(range(1, len(brief["beats"]) + 1))
    evaluation = brief["evaluation"]
    assert doc["goal"]["metric_label"] in evaluation["primary"]["metric"]
    assert evaluation["what_does_not_count"]
