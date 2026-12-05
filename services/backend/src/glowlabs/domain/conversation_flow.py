"""Conversation flow definition and its pure interpreter.

Adapted from ZernFlow (https://github.com/zernio-dev/zernflow, commit
e33ed4699b90b788fbebd8be38df437feebe2935, MIT, Copyright (c) 2026
getlate-dev; full notice in THIRD_PARTY_NOTICES.md):

* flow shape (nodes with ``id``/``type``/``data``, edges with ``source``/
  ``target``/``sourceHandle``): ``lib/flow-engine/types.ts``;
* comment keyword matching: ``matchCommentTrigger`` in
  ``lib/comment-processor.ts``;
* condition operators: ``evaluateCondition`` in ``lib/flow-engine/engine.ts``;
* traversal (one node at a time, first outgoing edge, ``handle:<name>`` picks
  the edge of a branching node, depth cap 50): ``traverseNodes`` in the same
  file.

Rewritten in Python and changed on purpose:

* no input or output: upstream nodes read and write Supabase and call the
  Zernio SDK while they run. Here a node only returns what it wants done (an
  *effect*); the caller decides what happens with it. That is what lets the
  outbound transport be replaced without touching this module;
* an empty keyword never matches (upstream: ``"text".includes("")`` is true,
  so an empty ``contains`` keyword matches every comment);
* a keyword is trimmed like the comment text;
* an unknown node type or a broken graph is an error of the definition,
  reported by ``flow_problem``, not skipped while running;
* condition fields come from the event and the variables the caller passes;
  upstream reads the contact row.

Node types of this slice: ``trigger`` (``commentKeyword``), ``condition``,
``privateReply``, ``upsertLead`` (local: upstream creates the contact in its
webhook route) and ``humanTakeover``. Delays, waits for input, AI replies and
HTTP requests are not ported.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

MAX_TRAVERSAL_DEPTH = 50  # upstream value
MATCH_TYPES = ("exact", "contains", "startsWith")
OPERATORS = ("equals", "not_equals", "contains", "exists", "gt", "lt")
NODE_TYPES = ("trigger", "condition", "privateReply", "upsertLead", "humanTakeover")
TRIGGER_COMMENT_KEYWORD = "commentKeyword"

# What a node may ask its caller to do. The caller returns the name of the
# outgoing handle to follow, or None for the node's single outgoing edge.
Effect = dict[str, Any]
EffectSink = Callable[[Effect], str | None]


def match_comment_keyword(trigger: dict[str, Any], *, text: str, post_id: str) -> dict[str, str] | None:
    """The keyword of ``trigger`` that matches the comment, or None.
    Case-insensitive; the comment is trimmed; ``contains`` unless stated."""
    text = text.lower().strip()
    if not text:
        return None
    post_ids = trigger.get("postIds") or []
    if post_ids and post_id not in post_ids:
        return None
    for keyword in trigger.get("keywords") or []:
        value = str(keyword.get("value", "")).lower().strip()
        if not value:
            continue
        match_type = keyword.get("matchType") or "contains"
        if (
            (match_type == "exact" and text == value)
            or (match_type == "contains" and value in text)
            or (match_type == "startsWith" and text.startswith(value))
        ):
            return {"value": keyword["value"], "matchType": match_type}
    return None


def _number(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")  # like Number("x"): every comparison is false


def evaluate_condition(actual: str | None, operator: str, expected: str) -> bool:
    if operator == "equals":
        return actual == expected
    if operator == "not_equals":
        return actual != expected
    if operator == "contains":
        return actual is not None and expected in actual
    if operator == "exists":
        return actual is not None and actual != ""
    if operator == "gt":
        return _number(actual) > _number(expected)
    if operator == "lt":
        return _number(actual) < _number(expected)
    return False


def _condition_handle(data: dict[str, Any], fields: dict[str, str]) -> str:
    results = [
        evaluate_condition(fields.get(c["field"]), c["operator"], str(c.get("value", "")))
        for c in data.get("conditions") or []
    ]
    passed = all(results) if data.get("logic", "and") == "and" else any(results)
    return "true" if passed else "false"


def interpolate(template: str, fields: dict[str, str]) -> str:
    """Replace ``{{name}}`` with a known field; an unknown name stays as written."""
    out = template
    for name, value in fields.items():
        out = out.replace("{{" + name + "}}", value)
    return out


def flow_problem(flow: Any) -> str | None:
    """Why ``flow`` cannot be run, or None. Checked before any event is run."""
    if not isinstance(flow, dict) or not isinstance(flow.get("key"), str):
        return "flow_malformed"
    nodes, edges = flow.get("nodes"), flow.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list) or not nodes:
        return "flow_malformed"
    ids: set[str] = set()
    triggers = 0
    for node in nodes:
        if not isinstance(node, dict) or not isinstance(node.get("id"), str):
            return "node_malformed"
        if node["id"] in ids:
            return "node_id_repeated"
        ids.add(node["id"])
        kind, data = node.get("type"), node.get("data")
        if kind not in NODE_TYPES or not isinstance(data, dict):
            return "node_type_unknown"
        if kind == "trigger":
            triggers += 1
            if data.get("triggerType") != TRIGGER_COMMENT_KEYWORD:
                return "trigger_type_unknown"
            keywords = data.get("keywords")
            if not isinstance(keywords, list) or not keywords:
                return "trigger_without_keyword"
            for keyword in keywords:
                if not isinstance(keyword, dict) or not str(keyword.get("value", "")).strip():
                    return "trigger_without_keyword"
                if keyword.get("matchType", "contains") not in MATCH_TYPES:
                    return "match_type_unknown"
        elif kind == "condition":
            for condition in data.get("conditions") or []:
                if not isinstance(condition, dict) or condition.get("operator") not in OPERATORS:
                    return "condition_malformed"
                if not isinstance(condition.get("field"), str):
                    return "condition_malformed"
            if data.get("logic", "and") not in ("and", "or"):
                return "condition_malformed"
        elif kind == "privateReply":
            if not isinstance(data.get("text"), str) or not data["text"].strip():
                return "reply_without_text"
        elif kind == "humanTakeover":
            if not isinstance(data.get("reason"), str) or not data["reason"].strip():
                return "handoff_without_reason"
    if triggers != 1:
        return "trigger_count"
    for edge in edges:
        if not isinstance(edge, dict):
            return "edge_malformed"
        if edge.get("source") not in ids or edge.get("target") not in ids:
            return "edge_unknown_node"
    return None


def _next_node(flow: dict[str, Any], node_id: str, handle: str | None) -> dict[str, Any] | None:
    outgoing = [e for e in flow["edges"] if e["source"] == node_id]
    if handle is not None:
        outgoing = [e for e in outgoing if e.get("sourceHandle") == handle]
    else:
        # Prefer the edge without a handle; upstream takes the first edge.
        outgoing = [e for e in outgoing if not e.get("sourceHandle")] or outgoing
    if not outgoing:
        return None
    return next((n for n in flow["nodes"] if n["id"] == outgoing[0]["target"]), None)


def run_flow(
    flow: dict[str, Any], *, text: str, post_id: str, fields: dict[str, str], on_effect: EffectSink
) -> dict[str, Any]:
    """Run one comment through ``flow``. Returns ``{"matched", "trigger",
    "steps", "stopped"}``; everything a node wants done goes to ``on_effect``.
    ``flow`` must have passed ``flow_problem``."""
    trigger = next(n for n in flow["nodes"] if n["type"] == "trigger")
    keyword = match_comment_keyword(trigger["data"], text=text, post_id=post_id)
    if keyword is None:
        return {"matched": False, "trigger": None, "steps": [], "stopped": "no_match"}

    steps: list[dict[str, Any]] = [{"node_id": trigger["id"], "type": "trigger", "outcome": "matched"}]
    matched = {"node_id": trigger["id"], "keyword": keyword["value"], "match_type": keyword["matchType"]}
    node = _next_node(flow, trigger["id"], None)
    depth = 0
    while node is not None:
        if depth >= MAX_TRAVERSAL_DEPTH:
            return {"matched": True, "trigger": matched, "steps": steps, "stopped": "max_depth"}
        depth += 1
        kind, data = node["type"], node["data"]
        handle: str | None = None
        outcome = "done"
        if kind == "condition":
            handle = _condition_handle(data, fields)
            outcome = handle
        elif kind == "privateReply":
            handle = on_effect({
                "type": "private_reply", "node_id": node["id"],
                "text": interpolate(data["text"], fields),
            })
            outcome = handle or "done"
            if _next_node(flow, node["id"], handle) is None:
                handle = None  # no edge for this outcome: follow the plain one
        elif kind == "upsertLead":
            on_effect({"type": "upsert_lead", "node_id": node["id"]})
        elif kind == "humanTakeover":
            on_effect({"type": "handoff", "node_id": node["id"], "reason": data["reason"]})
            steps.append({"node_id": node["id"], "type": kind, "outcome": "paused"})
            # Upstream: a human takeover pauses automation; nothing runs after it.
            return {"matched": True, "trigger": matched, "steps": steps, "stopped": "handoff"}
        steps.append({"node_id": node["id"], "type": kind, "outcome": outcome})
        node = _next_node(flow, node["id"], handle)
    return {"matched": True, "trigger": matched, "steps": steps, "stopped": "end"}
