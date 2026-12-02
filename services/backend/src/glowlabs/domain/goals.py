"""Brand goal rules. Pure functions, no I/O.

A goal states what a brand wants to move (metric), where the number comes from
(data source), from where to where (baseline, target, unit) and by when. The
rules below are also enforced by database constraints (migration 0004); this
module produces the per-field codes the web client translates.

Business outcomes are never inferred from engagement: a leads, conversions or
revenue metric needs a source that actually records those outcomes, and a sales
or leads goal needs an outcome metric.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

GOAL_TYPES = (
    "awareness", "engagement", "audience_growth", "traffic", "leads", "sales", "retention", "other",
)
METRICS = (
    "reach", "impressions", "followers", "engagement_rate", "video_views", "profile_visits",
    "link_clicks", "leads", "conversions", "revenue", "custom",
)
DATA_SOURCES = (
    "instagram_insights", "meta_ads", "web_analytics", "crm", "ecommerce", "manual", "other",
)
UNITS = ("count", "percent", "currency", "ratio")
DIRECTIONS = ("increase", "decrease")
BASELINE_NULL_REASONS = ("not_measured_yet", "not_available")
EDITABLE_STATUSES = ("draft", "active", "achieved", "missed")

OUTCOME_METRICS = frozenset({"leads", "conversions", "revenue"})
# Sources that only report social engagement and cannot observe an outcome.
ENGAGEMENT_ONLY_SOURCES = frozenset({"instagram_insights"})
METRICS_FOR_GOAL_TYPE = {
    "sales": frozenset({"conversions", "revenue", "custom"}),
    "leads": frozenset({"leads", "conversions", "custom"}),
}
# Metrics that count things (people, views, clicks, leads) are plain numbers:
# reach is never money or a percentage. Only "custom" is left unrestricted.
COUNT_METRICS = (
    "reach", "impressions", "followers", "video_views", "profile_visits", "link_clicks",
    "leads", "conversions",
)
UNITS_FOR_METRIC = {
    "revenue": frozenset({"currency"}),
    "engagement_rate": frozenset({"percent", "ratio"}),
    **{metric: frozenset({"count"}) for metric in COUNT_METRICS},
}
MAX_TIMEFRAME_DAYS = 366 * 5

GOAL_FIELDS = (
    "name", "goal_type", "metric", "metric_label", "data_source", "unit", "currency",
    "direction", "baseline_value", "baseline_null_reason", "target_value", "starts_on",
    "due_on", "status",
)


def goal_rules() -> dict[str, dict[str, list[str]]]:
    """The rules above as data, in the order the client should offer them.

    Derived from the same constants ``goal_issues`` uses, so the two cannot drift.
    """
    return {
        "units_for_metric": {
            m: [u for u in UNITS if m not in UNITS_FOR_METRIC or u in UNITS_FOR_METRIC[m]]
            for m in METRICS
        },
        "metrics_for_goal_type": {
            g: [m for m in METRICS if g not in METRICS_FOR_GOAL_TYPE or m in METRICS_FOR_GOAL_TYPE[g]]
            for g in GOAL_TYPES
        },
        "sources_for_metric": {
            m: [s for s in DATA_SOURCES if not (m in OUTCOME_METRICS and s in ENGAGEMENT_ONLY_SOURCES)]
            for m in METRICS
        },
    }


def goal_issues(goal: dict[str, Any]) -> list[dict[str, str]]:
    """Cross-field problems of a complete goal, as ``{field, code}`` items."""
    issues: list[dict[str, str]] = []

    def add(field: str, code: str) -> None:
        issues.append({"field": field, "code": code})

    metric, unit = goal["metric"], goal["unit"]
    baseline: Decimal | None = goal["baseline_value"]
    target: Decimal = goal["target_value"]
    starts_on: date = goal["starts_on"]
    due_on: date = goal["due_on"]

    allowed_metrics = METRICS_FOR_GOAL_TYPE.get(goal["goal_type"])
    if allowed_metrics is not None and metric not in allowed_metrics:
        add("metric", "metric_not_valid_for_goal_type")
    if metric in OUTCOME_METRICS and goal["data_source"] in ENGAGEMENT_ONLY_SOURCES:
        add("data_source", "source_cannot_measure_metric")
    if metric == "custom" and not goal["metric_label"]:
        add("metric_label", "required_for_custom_metric")

    allowed_units = UNITS_FOR_METRIC.get(metric)
    if allowed_units is not None and unit not in allowed_units:
        add("unit", "unit_not_valid_for_metric")
    if unit == "currency" and not goal["currency"]:
        add("currency", "currency_required")
    if unit != "currency" and goal["currency"]:
        add("currency", "currency_not_allowed")
    if unit == "percent":
        if target > 100:
            add("target_value", "percent_out_of_range")
        if baseline is not None and baseline > 100:
            add("baseline_value", "percent_out_of_range")

    if baseline is None and not goal["baseline_null_reason"]:
        add("baseline_value", "baseline_or_reason_required")
    if baseline is not None and goal["baseline_null_reason"]:
        add("baseline_null_reason", "reason_only_without_baseline")
    if baseline is not None:
        if goal["direction"] == "increase" and target <= baseline:
            add("target_value", "target_must_exceed_baseline")
        if goal["direction"] == "decrease" and target >= baseline:
            add("target_value", "target_must_be_below_baseline")

    if due_on <= starts_on:
        add("due_on", "due_before_start")
    elif (due_on - starts_on).days > MAX_TIMEFRAME_DAYS:
        add("due_on", "timeframe_too_long")

    return issues
