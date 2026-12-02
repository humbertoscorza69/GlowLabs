"""Synthetic evidence sets for the offline Evidence -> Brief slice. Pure data.

NOTHING HERE IS REAL. No account, Reel, number or date was collected from
Instagram or from any provider; nobody's content is described. The set is the
hand-written example of ``docs/examples/synthetic-brief-v1.json`` (a test pins
the two together), kept in the package so a job can use it without reading
files, the network or a provider.

The same set is used for every brand: it is sample evidence about a made-up
coffee niche, not research about the brand that asks for a brief.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

DEFAULT_SET = "synthetic_reels_coffee.v1"

_NA = {"saves": "not_available_from_source", "shares": "not_available_from_source"}


def _observation(
    obs_id: str, account: str, posted_at: str, duration: int, opening: str, fmt: str,
    views: int, likes: int | None, comments: int, relative: float | None,
) -> dict[str, Any]:
    reasons = dict(_NA) if likes is not None else {"likes": "hidden_by_account", **_NA}
    return {
        "id": obs_id, "account": account, "source_url": None,
        "source_url_null_reason": "synthetic_fixture",
        "posted_at": posted_at, "duration_seconds": duration, "opening": opening, "format": fmt,
        "metrics": {"views": views, "likes": likes, "comments": comments, "saves": None, "shares": None},
        "metric_null_reasons": reasons,
        "relative_performance": {
            "views_vs_account_median": relative,
            "null_reason": None if relative is not None else "insufficient_sample",
        },
    }


_SETS: dict[str, dict[str, Any]] = {
    DEFAULT_SET: {
        "set_id": DEFAULT_SET,
        "synthetic": True,
        "collection": {
            "provider": "none (synthetic fixture)",
            "collected_at": "2026-12-01T09:00:00Z",
            "collections_available": 1,
            "note": "One collection only: growth over time (velocity) cannot be computed, "
                    "so no Reel can be called a fresh trend.",
        },
        "reference_accounts": [
            {"ref": "account_a", "label": "Reference account A (synthetic)",
             "recent_reels_sampled": 12, "median_views": 10000, "median_null_reason": None},
            {"ref": "account_b", "label": "Reference account B (synthetic)",
             "recent_reels_sampled": 10, "median_views": 4000, "median_null_reason": None},
            {"ref": "account_c", "label": "Reference account C (synthetic)",
             "recent_reels_sampled": 2, "median_views": None,
             "median_null_reason": "insufficient_sample"},
        ],
        "observations": [
            _observation("obs-1", "account_a", "2026-11-20T17:30:00Z", 24,
                         "Close-up of hands pouring a filter coffee; no speech in the first 2 seconds",
                         "process_closeup", 21000, 1300, 42, 2.1),
            _observation("obs-2", "account_a", "2026-11-14T10:05:00Z", 41,
                         "Owner talking to camera about the weekend menu",
                         "talking_head", 7000, 310, 9, 0.7),
            _observation("obs-3", "account_b", "2026-11-22T08:15:00Z", 19,
                         "Close-up of latte art being poured, text overlay: 'Would you try this at home?'",
                         "process_closeup", 7200, 520, 31, 1.8),
            _observation("obs-4", "account_b", "2026-11-09T12:40:00Z", 37,
                         "Barista introducing a new bean, speaking to camera",
                         "talking_head", 3600, None, 12, 0.9),
            _observation("obs-5", "account_c", "2026-11-25T19:00:00Z", 15,
                         "Fast cuts of a crowded café with a popular audio track",
                         "montage", 52000, 2900, 64, None),
            _observation("obs-6", "account_a", "2026-11-27T16:45:00Z", 22,
                         "Close-up of beans dropping into a grinder, then the first pour",
                         "process_closeup", 16000, 980, 27, 1.6),
        ],
    },
}

EVIDENCE_SETS = tuple(_SETS)


def evidence_set(set_id: str) -> dict[str, Any] | None:
    """A copy of the named set, or ``None`` if it does not exist."""
    found = _SETS.get(set_id)
    return deepcopy(found) if found is not None else None
