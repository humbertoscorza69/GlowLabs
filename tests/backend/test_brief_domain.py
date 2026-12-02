"""The ``evidence_brief`` domain: packaged evidence set, the deterministic
template and the validation of a provider's answer. Pure, no database."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from glowlabs.domain import brief
from glowlabs.domain.brief import (
    GOAL_SNAPSHOT_FIELDS, compose_result, is_outcome_goal, output_problem, result_problem,
)
from glowlabs.domain.brief_template import draft_brief
from glowlabs.domain.synthetic_evidence import DEFAULT_SET, evidence_set

FIXTURE = Path(__file__).resolve().parents[2] / "docs" / "examples" / "synthetic-brief-v1.json"
GOAL_ID = "11111111-1111-4111-8111-111111111111"
BRAND = {"id": "22222222-2222-4222-8222-222222222222", "name": "Cafe Lumen", "industry": "Specialty coffee"}


@pytest.fixture(autouse=True)
def ids():
    """Override the database fixture of conftest: this module needs none."""
    return {}


def _goal(**overrides) -> dict:
    goal = {
        "id": GOAL_ID, "name": "Saturday tasting bookings", "goal_type": "sales", "metric": "custom",
        "metric_label": "Tasting bookings per month", "data_source": "manual", "unit": "count",
        "currency": None, "direction": "increase", "baseline_value": "12", "baseline_null_reason": None,
        "target_value": "20", "starts_on": "2027-01-01", "due_on": "2027-03-31", "status": "active",
        "version": 1,
    }
    goal.update(overrides)
    return goal


def _engagement_goal() -> dict:
    return _goal(name="Better engagement", goal_type="engagement", metric="engagement_rate", metric_label=None,
                 data_source="instagram_insights", unit="percent", baseline_value="2", target_value="4")


BOOKINGS, ENGAGEMENT = _goal(), _engagement_goal()


def _valid(goal: dict) -> dict:
    return draft_brief(BRAND, goal)


def _problem(output, goal=BOOKINGS) -> str | None:
    return output_problem(output, goal, evidence_set(DEFAULT_SET))


# --- evidence set -----------------------------------------------------------------


def test_the_packaged_evidence_set_equals_the_docs_fixture():
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    packaged = evidence_set(DEFAULT_SET)
    assert packaged["synthetic"] is True and packaged["set_id"] == DEFAULT_SET
    for key in ("collection", "reference_accounts", "observations"):
        assert packaged[key] == doc[key], key


def test_an_evidence_set_is_a_copy_and_an_unknown_one_is_none():
    first = evidence_set(DEFAULT_SET)
    first["observations"].clear()
    assert len(evidence_set(DEFAULT_SET)["observations"]) == 6
    assert evidence_set("nope") is None


# --- template ---------------------------------------------------------------------


@pytest.mark.parametrize("goal", [BOOKINGS, ENGAGEMENT], ids=["bookings", "engagement"])
def test_the_template_passes_the_validation(goal):
    draft = _valid(goal)
    assert _problem(draft, goal) is None
    assert draft["synthetic"] is True
    brief_doc, analysis = draft["brief"], draft["analysis"]
    assert brief_doc["hook"]["visual"] and brief_doc["cta"]["spoken"] and brief_doc["suggested_shots"]
    assert len(brief_doc["beats"]) >= 3
    assert [b["order"] for b in brief_doc["beats"]] == list(range(1, len(brief_doc["beats"]) + 1))
    assert brief_doc["evaluation"]["primary"]["goal_id"] == goal["id"]
    observations = {o["id"] for o in evidence_set(DEFAULT_SET)["observations"]}
    facts = {f["id"]: f for f in analysis["observed"]}
    for fact in facts.values():
        assert fact["based_on"] and set(fact["based_on"]) <= observations
    for hypothesis in analysis["hypotheses"]:
        assert hypothesis["label"] == "HYPOTHESIS"
        assert hypothesis["supported_by"] and set(hypothesis["supported_by"]) <= set(facts)
    assert brief_doc["from_insight"] in {h["id"] for h in analysis["hypotheses"]}


def test_the_bookings_evaluation_is_measured_where_the_outcome_is_recorded():
    evaluation = _valid(BOOKINGS)["brief"]["evaluation"]
    primary = evaluation["primary"]
    assert primary["metric"] == "Tasting bookings per month"
    assert primary["source"] == "a manual count kept by the brand"
    assert "engagement" not in json.dumps(primary).lower()
    assert "Tasting bookings per month" in evaluation["what_does_not_count"]
    assert "engagement" not in evaluation["what_does_not_count"].lower()


def test_the_engagement_evaluation_does_not_claim_sales():
    evaluation = _valid(ENGAGEMENT)["brief"]["evaluation"]
    assert evaluation["primary"]["metric"] == "engagement rate"
    assert evaluation["primary"]["source"] == "Instagram Insights"
    assert "not evidence of" in evaluation["what_does_not_count"]
    assert "revenue" in evaluation["what_does_not_count"]


def test_the_template_never_exceeds_the_text_limit_with_long_names():
    long_goal = _goal(name="G" * 200)
    assert _problem(draft_brief({"name": "B" * 200, "industry": "I" * 200}, long_goal), long_goal) is None


# --- output_problem ---------------------------------------------------------------


def _set(path, value):
    def mutate(draft):
        node = draft
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
    return mutate


def _delete(path):
    def mutate(draft):
        node = draft
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]
    return mutate


def _swap_beats(draft):
    beats = draft["brief"]["beats"]
    beats[0], beats[1] = beats[1], beats[0]


REJECTIONS = {
    "fact_unknown_observation": (_set(["analysis", "observed", 0, "based_on"], ["obs-99"]), BOOKINGS),
    "hypothesis_unknown_fact": (_set(["analysis", "hypotheses", 0, "supported_by"], ["fact-99"]), BOOKINGS),
    "hypothesis_not_labelled": (_set(["analysis", "hypotheses", 0, "label"], "FINDING"), BOOKINGS),
    "beats_out_of_order": (_swap_beats, BOOKINGS),
    "unknown_insight": (_set(["brief", "from_insight"], "hyp-99"), BOOKINGS),
    "other_goal_id": (_set(["brief", "evaluation", "primary", "goal_id"], "99999999-9999-4999-8999-999999999999"),
                      BOOKINGS),
    "engagement_replaces_outcome": (_set(["brief", "evaluation", "primary", "metric"], "engagement rate"),
                                    BOOKINGS),
    "other_source": (_set(["brief", "evaluation", "primary", "source"], "Instagram Insights"), BOOKINGS),
    "missing_cta": (_delete(["brief", "cta"]), BOOKINGS),
    "extra_top_level_key": (_set(["goal"], {"id": "x"}), BOOKINGS),
    "synthetic_false": (_set(["synthetic"], False), BOOKINGS),
    "too_long_text": (_set(["brief", "working_title"], "x" * 401), BOOKINGS),
}


@pytest.mark.parametrize("name", list(REJECTIONS))
def test_a_defective_answer_is_rejected(name):
    mutate, goal = REJECTIONS[name]
    draft = _valid(goal)
    assert _problem(draft, goal) is None
    mutate(draft)
    assert _problem(draft, goal) is not None, name


def test_text_of_exactly_the_limit_is_accepted():
    draft = _valid(BOOKINGS)
    draft["brief"]["working_title"] = "x" * 400
    assert _problem(draft) is None


@pytest.mark.parametrize("value", [None, [], "text", 3, [{"synthetic": True}]])
def test_a_non_object_is_rejected(value):
    assert _problem(value) == "unexpected_or_missing_properties"


def test_the_problem_never_echoes_the_answer():
    draft = _valid(BOOKINGS)
    draft["analysis"]["hypotheses"][0]["label"] = "SECRET-LABEL-TEXT"
    assert "SECRET-LABEL-TEXT" not in _problem(draft)


def test_an_answer_for_another_goal_is_rejected():
    assert _problem(_valid(BOOKINGS), ENGAGEMENT) is not None


# --- compose_result / result_problem ----------------------------------------------


def _compose(output=None, goal=BOOKINGS) -> dict:
    return compose_result(generator="fake", brand=BRAND, goal=goal, evidence=evidence_set(DEFAULT_SET),
                          output=output or _valid(goal))


def test_compose_takes_goal_and_evidence_from_the_platform():
    smuggled = {**_valid(BOOKINGS), "goal": {"id": "other"}, "evidence": {"synthetic": False},
                "generator": "evil", "brand": {"id": "x"}}
    result = _compose(smuggled)
    assert result["goal"] == BOOKINGS and result["evidence"] == evidence_set(DEFAULT_SET)
    assert result["generator"] == "fake" and result["brand"] == BRAND
    assert set(result) == {"synthetic", "generator", "brand", "goal", "evidence", "analysis", "brief"}
    assert result["synthetic"] is True
    assert set(result["goal"]) == set(GOAL_SNAPSHOT_FIELDS)
    assert result_problem(result) is None


def test_result_problem_rejects_a_goal_that_differs_from_the_evaluation():
    result = _compose()
    result["goal"]["id"] = "99999999-9999-4999-8999-999999999999"
    assert result_problem(result) == "invalid_result"


def test_result_problem_rejects_synthetic_false_and_malformed_results():
    result = _compose()
    result["synthetic"] = False
    assert result_problem(result) == "invalid_result"
    for broken in (None, [], {}, {**_compose(), "extra": 1}):
        assert result_problem(broken) == "invalid_result"
    short = _compose()
    del short["goal"]["version"]
    assert result_problem(short) == "invalid_result"
    unknown_observation = deepcopy(_compose())
    unknown_observation["evidence"]["observations"] = unknown_observation["evidence"]["observations"][:1]
    assert result_problem(unknown_observation) == "invalid_result"


# --- helpers ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("goal", "expected"),
    [
        (BOOKINGS, True),
        (_goal(goal_type="leads", metric="leads", data_source="crm", metric_label=None), True),
        (_goal(goal_type="other", metric="revenue", data_source="ecommerce", unit="currency"), True),
        (_goal(goal_type="other", metric="custom", data_source="crm"), True),
        (_goal(goal_type="other", metric="custom", data_source="instagram_insights"), False),
        (ENGAGEMENT, False),
        (_goal(goal_type="awareness", metric="reach", data_source="instagram_insights"), False),
    ],
)
def test_is_outcome_goal(goal, expected):
    assert is_outcome_goal(goal) is expected


def test_goal_snapshot_turns_decimals_and_dates_into_text():
    from datetime import date
    from decimal import Decimal

    row = {**_goal(), "baseline_value": Decimal("12.0000"), "target_value": Decimal("20"),
           "starts_on": date(2027, 1, 1), "due_on": date(2027, 3, 31), "id": GOAL_ID, "ignored": 1}
    snapshot = brief.goal_snapshot(row)
    assert set(snapshot) == set(GOAL_SNAPSHOT_FIELDS) and "ignored" not in snapshot
    assert (snapshot["baseline_value"], snapshot["starts_on"]) == ("12.0000", "2027-01-01")
    assert json.dumps(snapshot)
