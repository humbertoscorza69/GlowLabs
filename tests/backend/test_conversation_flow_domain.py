"""Pure tests of the conversation flow interpreter, the messaging policy gate,
dispatch and the ``conversation_flow`` run composition. No database."""

import copy
import socket

import pytest

from glowlabs.conversations.dispatch import dispatch_private_reply
from glowlabs.conversations.transport import FakeTransport, PrivateReply, Receipt, get_transport
from glowlabs.domain import conversation
from glowlabs.domain.conversation import PRICE_INQUIRY, result_problem, run_event
from glowlabs.domain.conversation_flow import (
    MAX_TRAVERSAL_DEPTH,
    evaluate_condition,
    flow_problem,
    match_comment_keyword,
    run_flow,
)
from glowlabs.domain.messaging_policy import (
    MAX_COMMENT_AGE_HOURS,
    MAX_REPLY_CHARS,
    POLICY_VERSION,
    evaluate_private_reply,
)

OK = {"messaging_enabled": True, "comment_age_hours": 1, "commenter_is_account": False}


def kw(value, match_type=None):
    return {"value": value} if match_type is None else {"value": value, "matchType": match_type}


# --- matcher: port of ZernFlow's matchCommentTrigger tests --------------------------


def test_contains_is_case_insensitive_and_the_default():
    t = {"keywords": [kw("Socrates")]}
    assert match_comment_keyword(t, text="love SOCRATES so much", post_id="p") == {
        "value": "Socrates", "matchType": "contains"}


def test_exact_matches_only_the_full_trimmed_text():
    t = {"keywords": [kw("price", "exact")]}
    assert match_comment_keyword(t, text="  PRICE ", post_id="p") is not None
    assert match_comment_keyword(t, text="price please", post_id="p") is None


def test_starts_with_matches_from_the_beginning_only():
    t = {"keywords": [kw("info", "startsWith")]}
    assert match_comment_keyword(t, text="info please", post_id="p") is not None
    assert match_comment_keyword(t, text="more info", post_id="p") is None


def test_post_ids_scope_the_trigger():
    t = {"keywords": [kw("promo")], "postIds": ["post-9"]}
    assert match_comment_keyword(t, text="promo", post_id="post-1") is None
    assert match_comment_keyword(t, text="promo", post_id="post-9") is not None


def test_no_keywords_and_no_match_return_none():
    assert match_comment_keyword({}, text="hello world", post_id="p") is None
    assert match_comment_keyword({"keywords": []}, text="hello", post_id="p") is None
    assert match_comment_keyword({"keywords": [kw("xyz")]}, text="hello world", post_id="p") is None


def test_empty_comment_text_never_matches():
    t = {"keywords": [kw("hi")]}
    assert match_comment_keyword(t, text="   ", post_id="p") is None
    assert match_comment_keyword(t, text="", post_id="p") is None


def test_deliberate_difference_an_empty_keyword_never_matches():
    for blank in ("", "   "):
        assert match_comment_keyword({"keywords": [kw(blank)]}, text="anything at all", post_id="p") is None
        assert match_comment_keyword({"keywords": [kw(blank, "startsWith")]}, text="anything", post_id="p") is None
    # A later valid keyword is still found after a blank one.
    assert match_comment_keyword({"keywords": [kw(""), kw("any")]}, text="anything", post_id="p")["value"] == "any"


def test_deliberate_difference_a_keyword_is_trimmed():
    assert match_comment_keyword({"keywords": [kw("  price  ", "exact")]}, text="price", post_id="p") is not None
    assert match_comment_keyword({"keywords": [kw(" price ")]}, text="the price?", post_id="p") is not None


# --- conditions ---------------------------------------------------------------------


@pytest.mark.parametrize("actual,operator,expected,result", [
    ("a", "equals", "a", True), ("a", "equals", "b", False), (None, "equals", "a", False),
    ("a", "not_equals", "b", True), ("a", "not_equals", "a", False), (None, "not_equals", "a", True),
    ("hello", "contains", "ell", True), ("hello", "contains", "x", False), (None, "contains", "x", False),
    ("x", "exists", "", True), ("", "exists", "", False), (None, "exists", "", False),
    ("10", "gt", "5", True), ("5", "gt", "10", False), ("5", "gt", "5", False), ("2.5", "gt", "2", True),
    ("3", "lt", "5", True), ("5", "lt", "3", False), ("5", "lt", "5", False),
    ("abc", "gt", "1", False), ("abc", "lt", "1", False), ("1", "gt", "abc", False), ("1", "lt", "abc", False),
    (None, "gt", "1", False), (None, "lt", "1", False),
    ("1", "unknown_operator", "1", False),
])
def test_evaluate_condition(actual, operator, expected, result):
    assert evaluate_condition(actual, operator, expected) is result


# --- flow_problem -------------------------------------------------------------------


def _flow(**changes):
    flow = copy.deepcopy(PRICE_INQUIRY)
    flow.update(changes)
    return flow


def _node(flow, node_id):
    return next(n for n in flow["nodes"] if n["id"] == node_id)


def test_the_shipped_flow_is_valid():
    assert flow_problem(PRICE_INQUIRY) is None


def _break(mutate):
    flow = copy.deepcopy(PRICE_INQUIRY)
    mutate(flow)
    return flow_problem(flow)


@pytest.mark.parametrize("code,mutate", [
    ("trigger_count", lambda f: f["nodes"].append(
        {"id": "t2", "type": "trigger", "data": {"triggerType": "commentKeyword", "keywords": [kw("x")]}})),
    ("trigger_count", lambda f: f.update(nodes=[n for n in f["nodes"] if n["type"] != "trigger"], edges=[])),
    ("node_type_unknown", lambda f: _node(f, "lead").update(type="httpRequest")),
    ("node_type_unknown", lambda f: _node(f, "lead").update(data="not a dict")),
    ("edge_unknown_node", lambda f: f["edges"].append({"id": "e9", "source": "handoff", "target": "ghost"})),
    ("edge_unknown_node", lambda f: f["edges"].append({"id": "e9", "source": "ghost", "target": "lead"})),
    ("edge_malformed", lambda f: f["edges"].append("e")),
    ("trigger_without_keyword", lambda f: _node(f, "trigger")["data"].update(keywords=[kw("")])),
    ("trigger_without_keyword", lambda f: _node(f, "trigger")["data"].update(keywords=[kw("   ")])),
    ("trigger_without_keyword", lambda f: _node(f, "trigger")["data"].update(keywords=[])),
    ("trigger_without_keyword", lambda f: _node(f, "trigger")["data"].pop("keywords")),
    ("trigger_type_unknown", lambda f: _node(f, "trigger")["data"].update(triggerType="storyReply")),
    ("match_type_unknown", lambda f: _node(f, "trigger")["data"].update(keywords=[kw("a", "regex")])),
    ("reply_without_text", lambda f: _node(f, "reply")["data"].update(text="")),
    ("reply_without_text", lambda f: _node(f, "reply")["data"].update(text="   ")),
    ("reply_without_text", lambda f: _node(f, "reply")["data"].pop("text")),
    ("handoff_without_reason", lambda f: _node(f, "handoff")["data"].update(reason=" ")),
    ("node_id_repeated", lambda f: f["nodes"].append({"id": "lead", "type": "upsertLead", "data": {}})),
    ("node_malformed", lambda f: f["nodes"].append({"type": "upsertLead", "data": {}})),
    ("node_malformed", lambda f: f["nodes"].append("x")),
    ("flow_malformed", lambda f: f.update(nodes=[])),
    ("flow_malformed", lambda f: f.update(edges="no")),
    ("flow_malformed", lambda f: f.pop("key")),
    ("condition_malformed", lambda f: f["nodes"].append({"id": "c", "type": "condition", "data": {
        "conditions": [{"field": "username", "operator": "regex", "value": "x"}]}})),
    ("condition_malformed", lambda f: f["nodes"].append({"id": "c", "type": "condition", "data": {
        "conditions": [{"field": 7, "operator": "equals", "value": "x"}]}})),
    ("condition_malformed", lambda f: f["nodes"].append({"id": "c", "type": "condition", "data": {
        "conditions": [], "logic": "xor"}})),
])
def test_flow_problem_codes(code, mutate):
    assert _break(mutate) == code


def test_flow_problem_rejects_non_dicts():
    for bad in (None, [], "flow", 3):
        assert flow_problem(bad) == "flow_malformed"


# --- run_flow -----------------------------------------------------------------------


def _chain(*middle, edges):
    return {
        "key": "t", "version": 1,
        "nodes": [{"id": "trigger", "type": "trigger", "data": {
            "triggerType": "commentKeyword", "keywords": [kw("go")]}}, *middle],
        "edges": edges,
    }


def _record():
    effects = []

    def sink(effect):
        effects.append(effect)
        return None
    return effects, sink


def _condition_flow():
    return _chain(
        {"id": "c", "type": "condition", "data": {"conditions": [
            {"field": "username", "operator": "equals", "value": "vip"}]}},
        {"id": "yes", "type": "humanTakeover", "data": {"reason": "vip"}},
        {"id": "no", "type": "upsertLead", "data": {}},
        edges=[
            {"id": "e0", "source": "trigger", "target": "c"},
            {"id": "e1", "source": "c", "target": "no", "sourceHandle": "false"},
            {"id": "e2", "source": "c", "target": "yes", "sourceHandle": "true"},
        ],
    )


def test_condition_node_branches_on_the_source_handle():
    flow = _condition_flow()
    assert flow_problem(flow) is None
    effects, sink = _record()
    run = run_flow(flow, text="go", post_id="p", fields={"username": "vip"}, on_effect=sink)
    assert [e["type"] for e in effects] == ["handoff"] and run["stopped"] == "handoff"
    assert [(s["node_id"], s["outcome"]) for s in run["steps"]] == [
        ("trigger", "matched"), ("c", "true"), ("yes", "paused")]

    effects, sink = _record()
    run = run_flow(flow, text="go", post_id="p", fields={"username": "other"}, on_effect=sink)
    assert [e["type"] for e in effects] == ["upsert_lead"] and run["stopped"] == "end"
    assert [(s["node_id"], s["outcome"]) for s in run["steps"]][1] == ("c", "false")


def test_condition_logic_or_and_missing_field():
    flow = _condition_flow()
    cond = _node(flow, "c")["data"]
    cond["conditions"] = [{"field": "username", "operator": "equals", "value": "vip"},
                          {"field": "platform", "operator": "equals", "value": "instagram"}]
    for logic, fields, handle in (("and", {"username": "vip", "platform": "instagram"}, "true"),
                                  ("and", {"username": "vip"}, "false"),
                                  ("or", {"username": "vip"}, "true"),
                                  ("or", {}, "false")):
        cond["logic"] = logic
        run = run_flow(flow, text="go", post_id="p", fields=fields, on_effect=lambda e: None)
        assert run["steps"][1]["outcome"] == handle, (logic, fields)


def test_a_cyclic_graph_stops_at_the_depth_cap():
    flow = _chain(
        {"id": "a", "type": "upsertLead", "data": {}},
        {"id": "b", "type": "upsertLead", "data": {}},
        edges=[{"id": "e0", "source": "trigger", "target": "a"},
               {"id": "e1", "source": "a", "target": "b"},
               {"id": "e2", "source": "b", "target": "a"}],
    )
    assert flow_problem(flow) is None
    effects, sink = _record()
    run = run_flow(flow, text="go", post_id="p", fields={}, on_effect=sink)
    assert run["stopped"] == "max_depth" and run["matched"] is True
    assert len(effects) == MAX_TRAVERSAL_DEPTH == 50
    assert len(run["steps"]) == MAX_TRAVERSAL_DEPTH + 1  # trigger + 50 nodes


def test_nothing_runs_after_a_human_takeover():
    flow = _chain(
        {"id": "h", "type": "humanTakeover", "data": {"reason": "r"}},
        {"id": "after", "type": "upsertLead", "data": {}},
        edges=[{"id": "e0", "source": "trigger", "target": "h"}, {"id": "e1", "source": "h", "target": "after"}],
    )
    effects, sink = _record()
    run = run_flow(flow, text="go", post_id="p", fields={}, on_effect=sink)
    assert [e["type"] for e in effects] == ["handoff"] and run["stopped"] == "handoff"
    assert run["steps"][-1] == {"node_id": "h", "type": "humanTakeover", "outcome": "paused"}


def test_private_reply_follows_its_handle_and_falls_back_to_the_plain_edge():
    flow = _chain(
        {"id": "r", "type": "privateReply", "data": {"text": "hi {{username}} {{unknown}}"}},
        {"id": "ok", "type": "upsertLead", "data": {}},
        {"id": "plain", "type": "humanTakeover", "data": {"reason": "p"}},
        edges=[{"id": "e0", "source": "trigger", "target": "r"},
               {"id": "e1", "source": "r", "target": "ok", "sourceHandle": "intended"},
               {"id": "e2", "source": "r", "target": "plain"}],
    )
    seen = []

    def sink(handle):
        def inner(effect):
            seen.append(effect)
            return handle if effect["type"] == "private_reply" else None
        return inner

    run = run_flow(flow, text="go", post_id="p", fields={"username": "ana"}, on_effect=sink("intended"))
    assert seen[0] == {"type": "private_reply", "node_id": "r", "text": "hi ana {{unknown}}"}
    assert [s["node_id"] for s in run["steps"]] == ["trigger", "r", "ok"]

    # Handle with no edge for it -> the edge without a handle, never another outcome's edge.
    run = run_flow(flow, text="go", post_id="p", fields={"username": "ana"}, on_effect=sink("denied"))
    assert run["steps"][1] == {"node_id": "r", "type": "privateReply", "outcome": "denied"}
    assert run["steps"][2]["node_id"] == "plain"

    run = run_flow(flow, text="go", post_id="p", fields={"username": "ana"}, on_effect=lambda e: None)
    assert run["steps"][1]["outcome"] == "done"


def test_no_match_runs_nothing():
    effects, sink = _record()
    run = run_flow(PRICE_INQUIRY, text="hello", post_id="p", fields={"username": "u"}, on_effect=sink)
    assert run == {"matched": False, "trigger": None, "steps": [], "stopped": "no_match"} and effects == []


