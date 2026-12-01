"""The synthetic ``structured_summary`` job kind (F2-01). Pure, no I/O.

It exists to exercise the provider interface end to end with the
deterministic fake: the output is derived from the brand row by a fixed
function and is marked ``"synthetic": true``. It is not a content feature
and says nothing about any real provider.
"""

from __future__ import annotations

from typing import Any

KIND = "structured_summary"
SCHEMA_VERSION = "structured_summary.v1"

# The document a provider is asked to satisfy. ``output_problem`` below is the
# hand-written check of exactly this schema (no schema library is installed).
OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "points", "synthetic"],
    "properties": {
        "title": {"type": "string", "minLength": 1, "maxLength": 80},
        "points": {
            "type": "array",
            "minItems": 1,
            "maxItems": 5,
            "items": {"type": "string", "minLength": 1, "maxLength": 200},
        },
        "synthetic": {"const": True},
    },
}

FAKE_BEHAVIORS = (
    "ok", "ok_usage_unavailable", "invalid_json", "schema_mismatch", "timeout",
    "auth_required", "rate_limited", "unavailable", "hang",
)

# Stages reported while the handler runs (translated by the web client).
STAGES = ("provider_call", "validate_output")


def output_problem(output: Any) -> str | None:
    """``None`` if ``output`` satisfies ``OUTPUT_SCHEMA``; otherwise a short
    identifier of the first problem. Never echoes the output itself."""
    if not isinstance(output, dict):
        return "not_an_object"
    if set(output) != {"title", "points", "synthetic"}:
        return "unexpected_or_missing_properties"
    title, points = output["title"], output["points"]
    if not isinstance(title, str) or not 1 <= len(title) <= 80:
        return "title"
    if not isinstance(points, list) or not 1 <= len(points) <= 5:
        return "points"
    if any(not isinstance(p, str) or not 1 <= len(p) <= 200 for p in points):
        return "points"
    if output["synthetic"] is not True:
        return "synthetic"
    return None


def summarize_brand(brand: dict[str, Any]) -> dict[str, Any]:
    """The fake's whole "intelligence": restate two brand fields."""
    name = str(brand.get("name") or "").strip() or "Unnamed brand"
    industry = str(brand.get("industry") or "").strip()
    title = f"{name}: {industry}" if industry else name
    points = [f"name: {name}"]
    if industry:
        points.append(f"industry: {industry}")
    return {"title": title[:80], "points": [p[:200] for p in points], "synthetic": True}
