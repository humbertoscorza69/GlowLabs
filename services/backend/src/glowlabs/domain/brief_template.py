"""The fake provider's whole "intelligence" for ``evidence_brief``: a fixed
template filled with the brand's name and the chosen goal. Pure, no I/O.

It is not an AI and it researches nothing. The analysis restates the
hand-written reading of the synthetic evidence set
(``docs/examples/synthetic-brief-v1.json``); the brief is the same example
with the brand and goal substituted. Useful to judge the *format* of a brief
and how the platform handles it; it says nothing about what a real provider
would write.
"""

from __future__ import annotations

from typing import Any

from glowlabs.domain.brief import is_outcome_goal, metric_label, source_label


def _clip(value: str, limit: int = 400) -> str:
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def _analysis(brand: str, metric: str) -> dict[str, Any]:
    return {
        "observed": [
            {"id": "fact-1", "based_on": ["obs-1", "obs-3", "obs-6"],
             "statement": "The three Reels that open with a process close-up have 1.6, 1.8 and 2.1 "
                          "times their own account's median views."},
            {"id": "fact-2", "based_on": ["obs-2", "obs-4"],
             "statement": "The two Reels that open with a person talking to camera have 0.7 and 0.9 "
                          "times their own account's median views."},
            {"id": "fact-3", "based_on": ["obs-5"],
             "statement": "The Reel with the most views in absolute terms (52,000) cannot be compared "
                          "with its account's usual performance: only two Reels of that account were sampled."},
            {"id": "fact-4", "based_on": ["obs-1", "obs-2", "obs-3", "obs-4", "obs-6"],
             "statement": "The process close-up Reels are shorter (19 to 24 seconds) than the "
                          "talking-to-camera ones (37 and 41 seconds)."},
        ],
        "hypotheses": [
            {"id": "hyp-1", "label": "HYPOTHESIS", "supported_by": ["fact-1", "fact-2"], "confidence": "low",
             "statement": "In this niche, opening on the product being made (not on a person talking) "
                          "may hold attention better in the first seconds.",
             "why_it_may_be_wrong": [
                 "Five Reels from two accounts is a very small sample.",
                 "Length differs between the two groups (fact-4), so the opening and the length "
                 "cannot be told apart.",
                 "Posting time, audio and topic were not controlled.",
             ]},
            {"id": "hyp-2", "label": "HYPOTHESIS", "supported_by": ["fact-4"], "confidence": "low",
             "statement": "Shorter Reels (under 25 seconds) may be watched to the end more often.",
             "why_it_may_be_wrong": [
                 "No retention data exists in this evidence; this is inferred from views only.",
             ]},
        ],
        "missing_evidence": [
            "Retention (how long people watched): not available, so 'holds attention' is not "
            "measured anywhere here.",
            "Saves and shares: not available from the source for any Reel.",
            "A second collection: without it, growth and freshness cannot be computed.",
            _clip(f"Any link between the reference Reels and {metric}: none exists. Views of other "
                  f"accounts say nothing about {brand}'s {metric}."),
            _clip(f"{brand}'s own Reels: none are in this evidence, so there is no own baseline for views."),
        ],
        "not_claimed": [
            "That a process close-up causes more views.",
            _clip(f"That more views lead to more {metric}."),
            "That any of these Reels is a current trend.",
        ],
    }


def _evaluation(brand: str, goal: dict[str, Any]) -> dict[str, Any]:
    metric, source = metric_label(goal), source_label(goal)
    diagnostics = [
        _clip(f"Views relative to {brand}'s own median, once at least 5 own Reels have been measured."),
    ]
    if is_outcome_goal(goal):
        # A business outcome is counted where it is recorded, on its own line.
        method = (f"Count {metric} recorded in {source} in the 14 days after posting and compare "
                  "with the 14 days before. Ask each customer how they heard about it.")
        threshold = (f"More {metric} than in the 14 days before, with at least two customers naming "
                     "Instagram. The brand sets the exact number.")
        does_not_count = (f"Likes, comments, views and reach are diagnostics only. They are never "
                          f"reported as {metric}.")
        diagnostics.append("Link clicks from the profile in the same 14 days, if the brand can read them.")
    else:
        method = (f"Read {metric} in {source} for the 14 days after posting and compare with the "
                  "14 days before.")
        threshold = (f"{metric.capitalize()} above the 14 days before. The brand sets the exact "
                     "number from the goal's baseline and target.")
        does_not_count = ("This goal is about attention, not sales: a good result here is not "
                          "evidence of bookings, leads or revenue.")
    return {
        "primary": {
            "goal_id": goal["id"], "metric": metric, "source": source,
            "method": _clip(method), "success_threshold": _clip(threshold),
        },
        "diagnostics": diagnostics,
        "what_does_not_count": _clip(does_not_count),
        "tests_hypothesis": "hyp-1 is not proven by one Reel. If the result is good, repeat with a "
                            "talking-to-camera opening on the same topic to compare.",
    }


def draft_brief(brand: dict[str, Any], goal: dict[str, Any]) -> dict[str, Any]:
    """``{synthetic, analysis, brief}`` for a brand and a goal snapshot."""
    name = str(brand.get("name") or "").strip() or "the brand"
    product = str(brand.get("industry") or "").strip().lower() or "the product"
    goal_name = str(goal.get("name") or "").strip() or "the goal"
    metric = metric_label(goal)
    outcome = is_outcome_goal(goal)
    action = f"{goal_name}: use the link in our profile." if outcome else f"Follow {name} for the next one."
    on_screen = f"{goal_name}: link in profile" if outcome else f"Follow {name}"
    destination = (
        "A page of the brand where the outcome is recorded (to be confirmed by the brand)."
        if outcome else "The brand's Instagram profile."
    )
    brief = {
        "from_insight": "hyp-1",
        "status": "draft_for_human_review",
        "working_title": _clip(f"{goal_name}, from the first close-up", 200),
        "hook": {
            "seconds": "0-2",
            "visual": _clip(f"Close-up of {product} being made at {name}: hands at work. No speech."),
            "text_overlay": _clip(f"{name}. {goal_name}."),
        },
        "beats": [
            {"order": 1, "seconds": "0-2", "what": "Hook: the making, close up."},
            {"order": 2, "seconds": "2-8",
             "what": _clip(f"What is on offer, shown rather than explained: the details of {goal_name}.")},
            {"order": 3, "seconds": "8-15",
             "what": "Two customers; one short natural reaction, no scripted line."},
            {"order": 4, "seconds": "15-20",
             "what": "One sentence to camera from the person who makes it: what you get."},
            {"order": 5, "seconds": "20-23", "what": "Call to action on screen and spoken."},
        ],
        "suggested_shots": [
            "Macro of the making (natural window light, 50 fps for a slight slow motion).",
            "Top-down of the finished product on the table.",
            "Over-the-shoulder of a customer trying it.",
            "Medium shot of the maker for the single spoken line.",
            "Static end frame with the call to action.",
        ],
        "cta": {"spoken": _clip(action), "on_screen": _clip(on_screen), "destination": destination},
        "evaluation": _evaluation(name, goal),
    }
    return {"synthetic": True, "analysis": _analysis(name, metric), "brief": brief}
