"""Messaging policy gate, dispatch, fake transport and the composed run of the
offline conversation slice. Pure: no database, no network."""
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



# --- messaging policy ---------------------------------------------------------------


def test_policy_allows_the_ok_case():
    decision = evaluate_private_reply(text="hello", eligibility=OK)
    assert decision == {"allowed": True, "reason": None, "policy_version": POLICY_VERSION,
                        "facts": OK, "facts_source": "synthetic_event"}


@pytest.mark.parametrize("text,facts,reason", [
    ("hi", {**OK, "commenter_is_account": True}, "self_comment"),
    ("hi", {**OK, "messaging_enabled": False}, "messaging_not_enabled"),
    ("hi", {**OK, "comment_age_hours": 168.5}, "comment_too_old"),
    ("hi", {**OK, "comment_age_hours": 200}, "comment_too_old"),
    ("   ", OK, "reply_empty"),
    ("", OK, "reply_empty"),
    ("x" * (MAX_REPLY_CHARS + 1), OK, "reply_too_long"),
])
def test_policy_denial_reasons(text, facts, reason):
    decision = evaluate_private_reply(text=text, eligibility=facts)
    assert (decision["allowed"], decision["reason"]) == (False, reason)


def test_policy_boundaries():
    assert MAX_COMMENT_AGE_HOURS == 168
    assert evaluate_private_reply(text="hi", eligibility={**OK, "comment_age_hours": 168})["allowed"] is True
    assert evaluate_private_reply(text="hi", eligibility={**OK, "comment_age_hours": 168.01})["reason"] == "comment_too_old"
    assert evaluate_private_reply(text="x" * MAX_REPLY_CHARS, eligibility=OK)["allowed"] is True


def test_the_first_denying_rule_decides():
    everything_wrong = {"messaging_enabled": False, "comment_age_hours": 999, "commenter_is_account": True}
    assert evaluate_private_reply(text="", eligibility=everything_wrong)["reason"] == "self_comment"
    no_self = {**everything_wrong, "commenter_is_account": False}
    assert evaluate_private_reply(text="", eligibility=no_self)["reason"] == "messaging_not_enabled"
    enabled = {**no_self, "messaging_enabled": True}
    assert evaluate_private_reply(text="", eligibility=enabled)["reason"] == "comment_too_old"
    fresh = {**enabled, "comment_age_hours": 0}
    assert evaluate_private_reply(text="", eligibility=fresh)["reason"] == "reply_empty"
    assert evaluate_private_reply(text="x" * 1000, eligibility=fresh)["reason"] == "reply_too_long"


@pytest.mark.parametrize("eligibility", [
    None, "yes", [], {}, {"messaging_enabled": True}, {"comment_age_hours": 1},
    {**OK, "messaging_enabled": "true"}, {**OK, "comment_age_hours": "1"}, {**OK, "comment_age_hours": True},
    {**OK, "comment_age_hours": -1}, {**OK, "commenter_is_account": "no"},
])
def test_bad_eligibility_is_eligibility_missing(eligibility):
    decision = evaluate_private_reply(text="hi", eligibility=eligibility)
    assert (decision["allowed"], decision["reason"]) == (False, "eligibility_missing")


def test_commenter_is_account_defaults_to_false():
    facts = {"messaging_enabled": True, "comment_age_hours": 1}
    assert evaluate_private_reply(text="hi", eligibility=facts)["allowed"] is True


def test_the_policy_is_deterministic():
    for facts in (OK, {**OK, "comment_age_hours": 500}, None):
        assert evaluate_private_reply(text="hi", eligibility=facts) == evaluate_private_reply(
            text="hi", eligibility=copy.deepcopy(facts))


# --- dispatch -----------------------------------------------------------------------


class Recording:
    name = "recording"

    def __init__(self):
        self.calls: list[PrivateReply] = []

    def send_private_reply(self, reply):
        self.calls.append(reply)
        return Receipt(transport="fake", status="simulated", simulated=True, reference="ref-1")


class Exploding:
    name = "exploding"

    def send_private_reply(self, reply):
        raise AssertionError("the transport must not be called")


@pytest.mark.parametrize("text,facts", [
    ("hi", {**OK, "messaging_enabled": False}), ("hi", {**OK, "comment_age_hours": 169}),
    ("hi", {**OK, "commenter_is_account": True}), ("", OK), ("x" * 641, OK), ("hi", None), ("hi", {}),
])
def test_a_denying_policy_never_calls_the_transport(text, facts):
    outcome = dispatch_private_reply(transport=Exploding(), account_ref="a", comment_id="c1", text=text,
                                     eligibility=facts, idempotency_key="k")
    assert outcome["receipt"] is None and outcome["policy"]["allowed"] is False


def test_an_allowed_reply_calls_the_transport_once_with_comment_and_key():
    transport = Recording()
    outcome = dispatch_private_reply(transport=transport, account_ref="acct", comment_id="c1", text="hello",
                                     eligibility=OK, idempotency_key="evt:node")
    assert transport.calls == [PrivateReply(account_ref="acct", comment_id="c1", text="hello",
                                            idempotency_key="evt:node")]
    assert outcome["policy"]["allowed"] is True
    assert outcome["receipt"] == {"transport": "fake", "status": "simulated", "simulated": True,
                                  "reference": "ref-1"}


def test_only_the_fake_transport_exists():
    assert isinstance(get_transport(None), FakeTransport) and isinstance(get_transport("fake"), FakeTransport)
    for name in ("meta", "instagram", "", "FAKE"):
        with pytest.raises(ValueError):
            get_transport(name)


def test_fake_transport_is_deterministic_and_does_no_io(monkeypatch):
    def no_socket(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", no_socket)
    monkeypatch.setattr(socket, "create_connection", no_socket)
    reply = PrivateReply(account_ref="a", comment_id="c", text="t", idempotency_key="k")
    first = FakeTransport().send_private_reply(reply)
    assert first == FakeTransport().send_private_reply(reply)
    assert (first.transport, first.status, first.simulated) == ("fake", "simulated", True)
    assert first.reference.startswith("simulated-")
    result = run_event(event=_event(), flow_name=conversation.DEFAULT_FLOW, transport=FakeTransport())
    assert result["outcome"] == "reply_intended"


# --- run_event and result_problem ---------------------------------------------------


def _event(**changes):
    event = {
        "id": "11111111-1111-1111-1111-111111111111", "platform": "instagram", "kind": "comment",
        "source": "synthetic", "external_event_id": "ext-1", "post_id": "post-1", "comment_id": "c-1",
        "author_id": "u-1", "author_username": "ana", "body": "What is the PRICE?", "eligibility": dict(OK),
    }
    event.update(changes)
    return event


def _run(**changes):
    return run_event(event=_event(**changes), flow_name=conversation.DEFAULT_FLOW, transport=FakeTransport())


def test_an_allowed_event_yields_reply_lead_and_handoff():
    result = _run()
    assert result["schema_version"] == "conversation_flow.v1" and result["simulated"] is True
    assert result["outcome"] == "reply_intended" and result["stopped"] == "handoff"
    reply = result["reply"]
    assert (reply["simulated"], reply["status"], reply["transport"]) == (True, "simulated", "fake")
    assert reply["text"].startswith("Hi ana,") and reply["node_id"] == "reply"
    assert result["policy"]["allowed"] is True and result["policy"]["node_id"] == "reply"
    assert result["lead"] == {"node_id": "lead", "platform": "instagram", "platform_user_id": "u-1",
                              "username": "ana", "source": "instagram_comment"}
    assert result["handoff"] == {"node_id": "handoff", "reason": "price_inquiry"}
    assert "eligibility" not in result["event"]
    assert result_problem(result) is None


@pytest.mark.parametrize("facts,reason", [
    ({**OK, "messaging_enabled": False}, "messaging_not_enabled"),
    ({**OK, "comment_age_hours": 200}, "comment_too_old"),
    ({**OK, "commenter_is_account": True}, "self_comment"),
    (None, "eligibility_missing"),
])
def test_a_denied_event_keeps_lead_and_handoff_but_has_no_reply(facts, reason):
    result = _run(eligibility=facts)
    assert result["outcome"] == "reply_denied" and result["reply"] is None
    assert result["policy"]["allowed"] is False and result["policy"]["reason"] == reason
    assert result["lead"] is not None and result["handoff"] is not None
    assert result_problem(result) is None


def test_a_comment_without_the_keyword_is_no_match():
    result = _run(body="Lovely photo!")
    assert result["outcome"] == "no_match" and result["matched"] is False and result["stopped"] == "no_match"
    assert all(result[k] is None for k in ("reply", "policy", "lead", "handoff"))
    assert result_problem(result) is None


def test_run_event_raises_a_code_for_unrunnable_input(monkeypatch):
    with pytest.raises(ValueError, match="flow_unknown"):
        run_event(event=_event(), flow_name="nope.v9", transport=FakeTransport())
    with pytest.raises(ValueError, match="event_malformed"):
        run_event(event=_event(body=""), flow_name=conversation.DEFAULT_FLOW, transport=FakeTransport())
    with pytest.raises(ValueError, match="event_malformed"):
        run_event(event=None, flow_name=conversation.DEFAULT_FLOW, transport=FakeTransport())
    with pytest.raises(ValueError, match="event_kind_unsupported"):
        run_event(event=_event(platform="tiktok"), flow_name=conversation.DEFAULT_FLOW, transport=FakeTransport())
    broken = copy.deepcopy(PRICE_INQUIRY)
    broken["nodes"] = [n for n in broken["nodes"] if n["type"] != "trigger"]
    monkeypatch.setitem(conversation.FLOWS, "broken.v1", broken)
    with pytest.raises(ValueError, match="trigger_count"):
        run_event(event=_event(), flow_name="broken.v1", transport=FakeTransport())


def test_a_second_private_reply_node_is_skipped():
    flow = copy.deepcopy(PRICE_INQUIRY)
    flow["nodes"].insert(2, {"id": "reply2", "type": "privateReply", "data": {"text": "again"}})
    flow["edges"] = [{"id": "e1", "source": "trigger", "target": "reply"},
                     {"id": "e1b", "source": "reply", "target": "reply2"},
                     {"id": "e2", "source": "reply2", "target": "lead"},
                     {"id": "e3", "source": "lead", "target": "handoff"}]
    calls = Recording()
    conversation.FLOWS["double.v1"] = flow
    try:
        result = run_event(event=_event(), flow_name="double.v1", transport=calls)
    finally:
        del conversation.FLOWS["double.v1"]
    assert len(calls.calls) == 1 and result["reply"]["node_id"] == "reply"


@pytest.mark.parametrize("name,tamper,expected", [
    ("reply with a denying policy", lambda r: r["policy"].update(allowed=False, reason="self_comment"),
     "invalid_result"),
    ("reply not simulated", lambda r: r["reply"].update(simulated=False), "invalid_result"),
    ("reply status sent", lambda r: r["reply"].update(status="sent"), "invalid_result"),
    ("transport not fake", lambda r: r["reply"].update(transport="meta"), "invalid_result"),
    ("wrong channel", lambda r: r["reply"].update(channel="dm"), "invalid_result"),
    ("lead of another author", lambda r: r["lead"].update(platform_user_id="someone-else"), "invalid_result"),
    ("lead of another source", lambda r: r["lead"].update(source="import"), "invalid_result"),
    ("handoff without lead", lambda r: r.update(lead=None), "invalid_result"),
    ("wrong schema", lambda r: r.update(schema_version="conversation_flow.v2"), "unexpected_schema_version"),
    ("not simulated", lambda r: r.update(simulated=False), "invalid_result"),
    ("unknown outcome", lambda r: r.update(outcome="sent"), "invalid_result"),
    ("intended without a reply", lambda r: r.update(reply=None), "invalid_result"),
    ("no_match with a reply", lambda r: r.update(outcome="no_match"), "invalid_result"),
    ("event of another platform", lambda r: r["event"].update(platform="tiktok"), "invalid_result"),
    ("policy allowed with a reason", lambda r: r["policy"].update(reason="x"), "invalid_result"),
])
def test_result_problem_rejects_tampered_results(name, tamper, expected):
    result = _run()
    assert result_problem(result) is None
    tamper(result)
    assert result_problem(result) == expected, name


def test_result_problem_rejects_inconsistent_denials():
    denied = _run(eligibility={**OK, "messaging_enabled": False})
    denied["outcome"] = "reply_intended"
    assert result_problem(denied) == "invalid_result"
    denied = _run(eligibility={**OK, "messaging_enabled": False})
    denied["policy"]["allowed"] = True
    assert result_problem(denied) == "invalid_result"
    for bad in (None, [], "x", {}):
        assert result_problem(bad) == "unexpected_schema_version"
