"""The ``evidence_brief`` job kind: Evidence -> Brief, offline (F3 preview on
the F2-01 provider slice). Pure, no I/O.

A brief is requested for one goal of one brand. The job's stored result
(``evidence_brief.v1``) is composed by the platform, not by the provider:

    synthetic   always true in this slice
    generator   the provider's name ("fake": a fixed template, not an AI)
    brand       id, name, industry (from the tenant's own row)
    goal        the goal as it was when the brief was requested
    evidence    the synthetic evidence set that was used
    analysis    observed facts, hypotheses, missing evidence, what is not claimed
    brief       hook, ordered beats, suggested shots, CTA, evaluation

The provider only returns ``{synthetic, analysis, brief}``. It cannot change
the goal or the evidence, every fact must point at observations that exist,
every hypothesis at facts that exist, and the evaluation's primary measure is
always the goal itself: engagement never stands in for an outcome.
"""

from __future__ import annotations

from typing import Any

from glowlabs.domain.goals import ENGAGEMENT_ONLY_SOURCES, METRICS_FOR_GOAL_TYPE, OUTCOME_METRICS

KIND = "evidence_brief"
SCHEMA_VERSION = "evidence_brief.v1"
STAGES = ("provider_call", "validate_output")
MAX_TEXT = 400

GOAL_SNAPSHOT_FIELDS = (
    "id", "name", "goal_type", "metric", "metric_label", "data_source", "unit", "currency",
    "direction", "baseline_value", "baseline_null_reason", "target_value", "starts_on",
    "due_on", "status", "version",
)
_TEXT_FIELDS = {"baseline_value", "target_value", "starts_on", "due_on", "id"}

# What a provider is asked to return (documentation of the contract; the
# hand-written check is ``output_problem``).
OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["synthetic", "analysis", "brief"],
    "properties": {
        "synthetic": {"const": True},
        "analysis": {"required": ["observed", "hypotheses", "missing_evidence", "not_claimed"]},
        "brief": {
            "required": [
                "from_insight", "status", "working_title", "hook", "beats", "suggested_shots",
                "cta", "evaluation",
            ]
        },
    },
}

_METRIC_WORDS = {
    "reach": "reach", "impressions": "impressions", "followers": "followers",
    "engagement_rate": "engagement rate", "video_views": "video views",
    "profile_visits": "profile visits", "link_clicks": "link clicks", "leads": "leads",
    "conversions": "conversions", "revenue": "revenue",
}
_SOURCE_WORDS = {
    "instagram_insights": "Instagram Insights", "meta_ads": "Meta Ads",
    "web_analytics": "web analytics", "crm": "the CRM", "ecommerce": "the online shop",
    "manual": "a manual count kept by the brand", "other": "the source named in the goal",
}


def goal_snapshot(row: dict[str, Any]) -> dict[str, Any]:
    """The goal as plain JSON values (decimals and dates as text)."""
    snapshot: dict[str, Any] = {}
    for field in GOAL_SNAPSHOT_FIELDS:
        value = row[field]
        snapshot[field] = str(value) if field in _TEXT_FIELDS and value is not None else value
    return snapshot


def is_outcome_goal(goal: dict[str, Any]) -> bool:
    """A goal about a business outcome (bookings, leads, sales): it has to be
    measured where the outcome is recorded, never through engagement."""
    if goal.get("goal_type") in METRICS_FOR_GOAL_TYPE or goal.get("metric") in OUTCOME_METRICS:
        return True
    return goal.get("metric") == "custom" and goal.get("data_source") not in ENGAGEMENT_ONLY_SOURCES


def metric_label(goal: dict[str, Any]) -> str:
    if goal.get("metric") == "custom":
        return str(goal.get("metric_label") or "the custom metric of the goal")
    return _METRIC_WORDS.get(str(goal.get("metric")), str(goal.get("metric")))


def source_label(goal: dict[str, Any]) -> str:
    return _SOURCE_WORDS.get(str(goal.get("data_source")), str(goal.get("data_source")))


# --- validation ---------------------------------------------------------------


def _text(value: Any) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= MAX_TEXT


def _texts(value: Any, low: int, high: int) -> bool:
    return isinstance(value, list) and low <= len(value) <= high and all(_text(v) for v in value)


def _refs(value: Any, known: set[str]) -> bool:
    return isinstance(value, list) and len(value) >= 1 and all(isinstance(v, str) and v in known for v in value)


def _keys(value: Any, keys: set[str]) -> bool:
    return isinstance(value, dict) and set(value) == keys


def _analysis_problem(analysis: Any, observation_ids: set[str]) -> tuple[str | None, set[str]]:
    if not _keys(analysis, {"observed", "hypotheses", "missing_evidence", "not_claimed"}):
        return "analysis", set()
    facts: set[str] = set()
    observed = analysis["observed"]
    if not isinstance(observed, list) or not 1 <= len(observed) <= 10:
        return "analysis.observed", set()
    for fact in observed:
        if not _keys(fact, {"id", "statement", "based_on"}) or not _text(fact["id"]) or fact["id"] in facts:
            return "analysis.observed", set()
        if not _text(fact["statement"]) or not _refs(fact["based_on"], observation_ids):
            return "analysis.observed.based_on", set()
        facts.add(fact["id"])
    hypotheses: set[str] = set()
    listed = analysis["hypotheses"]
    if not isinstance(listed, list) or not 1 <= len(listed) <= 5:
        return "analysis.hypotheses", set()
    for item in listed:
        wanted = {"id", "label", "statement", "supported_by", "confidence", "why_it_may_be_wrong"}
        if not _keys(item, wanted) or not _text(item["id"]) or item["id"] in hypotheses:
            return "analysis.hypotheses", set()
        # An explanation is never presented as a finding.
        if item["label"] != "HYPOTHESIS" or item["confidence"] not in ("low", "medium", "high"):
            return "analysis.hypotheses.label", set()
        if not _text(item["statement"]) or not _refs(item["supported_by"], facts):
            return "analysis.hypotheses.supported_by", set()
        if not _texts(item["why_it_may_be_wrong"], 1, 6):
            return "analysis.hypotheses.why_it_may_be_wrong", set()
        hypotheses.add(item["id"])
    if not _texts(analysis["missing_evidence"], 1, 10) or not _texts(analysis["not_claimed"], 1, 10):
        return "analysis.missing_evidence", set()
    return None, hypotheses


def _brief_problem(brief: Any, hypotheses: set[str], goal: dict[str, Any]) -> str | None:
    wanted = {
        "from_insight", "status", "working_title", "hook", "beats", "suggested_shots", "cta",
        "evaluation",
    }
    if not _keys(brief, wanted):
        return "brief"
    if brief["from_insight"] not in hypotheses or brief["status"] != "draft_for_human_review":
        return "brief.from_insight"
    if not _text(brief["working_title"]):
        return "brief.working_title"
    hook = brief["hook"]
    if not _keys(hook, {"seconds", "visual", "text_overlay"}) or not all(_text(v) for v in hook.values()):
        return "brief.hook"
    beats = brief["beats"]
    if not isinstance(beats, list) or not 3 <= len(beats) <= 8:
        return "brief.beats"
    for index, beat in enumerate(beats, start=1):
        if not _keys(beat, {"order", "seconds", "what"}) or beat["order"] != index:
            return "brief.beats.order"
        if isinstance(beat["order"], bool) or not _text(beat["seconds"]) or not _text(beat["what"]):
            return "brief.beats"
    if not _texts(brief["suggested_shots"], 1, 8):
        return "brief.suggested_shots"
    cta = brief["cta"]
    if not _keys(cta, {"spoken", "on_screen", "destination"}) or not all(_text(v) for v in cta.values()):
        return "brief.cta"
    evaluation = brief["evaluation"]
    wanted = {"primary", "diagnostics", "what_does_not_count", "tests_hypothesis"}
    if not _keys(evaluation, wanted):
        return "brief.evaluation"
    primary = evaluation["primary"]
    wanted = {"goal_id", "metric", "source", "method", "success_threshold"}
    if not _keys(primary, wanted) or not all(_text(v) for v in primary.values()):
        return "brief.evaluation.primary"
    # The result is judged by the chosen goal, measured where the goal says.
    if primary["goal_id"] != goal["id"] or primary["metric"] != metric_label(goal):
        return "brief.evaluation.primary.goal"
    if primary["source"] != source_label(goal):
        return "brief.evaluation.primary.source"
    if not _texts(evaluation["diagnostics"], 0, 6):
        return "brief.evaluation.diagnostics"
    if not _text(evaluation["what_does_not_count"]) or not _text(evaluation["tests_hypothesis"]):
        return "brief.evaluation.what_does_not_count"
    return None


def output_problem(output: Any, goal: dict[str, Any], evidence: dict[str, Any]) -> str | None:
    """``None`` if a provider's ``output`` is an acceptable brief for this goal
    and this evidence; otherwise a short identifier of the first problem.
    Never echoes the output itself."""
    if not _keys(output, {"synthetic", "analysis", "brief"}):
        return "unexpected_or_missing_properties"
    if output["synthetic"] is not True:
        return "synthetic"
    observation_ids = {o["id"] for o in evidence["observations"]}
    problem, hypotheses = _analysis_problem(output["analysis"], observation_ids)
    return problem or _brief_problem(output["brief"], hypotheses, goal)


def compose_result(
    *, generator: str, brand: dict[str, Any], goal: dict[str, Any], evidence: dict[str, Any],
    output: dict[str, Any],
) -> dict[str, Any]:
    """The stored document. Goal and evidence come from the platform's input,
    never from the provider's answer."""
    return {
        "synthetic": True,
        "generator": generator,
        "brand": {"id": str(brand["id"]), "name": brand.get("name"), "industry": brand.get("industry")},
        "goal": goal,
        "evidence": evidence,
        "analysis": output["analysis"],
        "brief": output["brief"],
    }


def result_problem(result: Any) -> str | None:
    """The worker's check of a handler result of this kind."""
    wanted = {"synthetic", "generator", "brand", "goal", "evidence", "analysis", "brief"}
    if not _keys(result, wanted) or result["synthetic"] is not True or not _text(result["generator"]):
        return "invalid_result"
    goal, evidence, brand = result["goal"], result["evidence"], result["brand"]
    if not _keys(brand, {"id", "name", "industry"}):
        return "invalid_result"
    if not isinstance(goal, dict) or set(goal) != set(GOAL_SNAPSHOT_FIELDS) or not _text(goal["id"]):
        return "invalid_result"
    if not isinstance(evidence, dict) or evidence.get("synthetic") is not True:
        return "invalid_result"
    observations = evidence.get("observations")
    if not isinstance(observations, list) or not all(isinstance(o, dict) and _text(o.get("id")) for o in observations):
        return "invalid_result"
    inner = {"synthetic": True, "analysis": result["analysis"], "brief": result["brief"]}
    return "invalid_result" if output_problem(inner, goal, evidence) else None
