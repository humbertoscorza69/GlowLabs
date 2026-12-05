"""The offline conversation slice through the API with a real worker and the
real handler process. No AI provider is configured anywhere in this file: the
flow needs none."""

import uuid

import pytest
from sqlalchemy import text

from conftest import ApiClient, job_row, scalar
from glowlabs.domain import conversation
from glowlabs.domain.permissions import role_can
from glowlabs.worker.main import Worker
from provider_helpers import script

OK = {"messaging_enabled": True, "comment_age_hours": 2, "commenter_is_account": False}


def events_url(ids, org="org_a", brand="brand_a", suffix="/conversation-events/synthetic"):
    return f"/api/v1/orgs/{ids[org]}/brands/{ids[brand]}{suffix}"


def trace_url(ids, event_id, org="org_a"):
    return f"/api/v1/orgs/{ids[org]}/conversation-events/{event_id}"


def comment(n=1, **changes):
    body = {
        "external_event_id": f"evt-{n}", "post_id": "post-1", "comment_id": f"cmt-{n}",
        "author_id": "ig-user-1", "author_username": "ana.lopez", "text": "What is the PRICE?",
        "eligibility": dict(OK),
    }
    body.update(changes)
    return body


def post(client, ids, body, org="org_a", brand="brand_a"):
    return client.post(events_url(ids, org, brand), json=body)


def run_worker(settings, worker_engine, **kwargs):
    assert Worker(settings, worker_engine, **kwargs).run_once()


def counts(owner_engine) -> dict:
    return {t: scalar(owner_engine, f"SELECT count(*) FROM {t}") for t in (
        "conversation_events", "contacts", "reply_intents", "handoffs", "jobs")}


def conversation_audit(owner_engine) -> list[dict]:
    with owner_engine.connect() as conn:
        return [dict(r) for r in conn.execute(text(
            "SELECT organization_id, action, data, job_id FROM audit_events"
            " WHERE action LIKE 'conversation.%' ORDER BY created_at, id")).mappings()]


@pytest.fixture
def done(alice, ids, settings, worker_engine):
    """The first comment, posted and processed: the 201 body."""
    response = post(alice, ids, comment())
    assert response.status_code == 201, response.text
    run_worker(settings, worker_engine)
    return response.json()


# --- happy path -------------------------------------------------------------------


def test_a_price_comment_is_run_and_traced(alice, ids, owner_engine, settings, worker_engine):
    response = post(alice, ids, comment())
    assert response.status_code == 201, response.text
    event = response.json()
    assert event["duplicate"] is False and event["job_id"] and event["outcome"] is None
    assert event["source"] == "synthetic" and event["platform"] == "instagram"

    run_worker(settings, worker_engine)
    trace = alice.get(trace_url(ids, event["id"])).json()
    assert trace["simulated"] is True and "No message was sent" in trace["notice"]
    assert trace["event"]["outcome"] == "reply_intended" and trace["event"]["denial_reason"] is None
    assert trace["job"]["status"] == "succeeded"
    assert trace["policy"]["allowed"] is True

    (intent,) = trace["reply_intents"]
    assert (intent["status"], intent["transport"], intent["channel"]) == (
        "simulated", "fake", "instagram_private_reply")
    assert intent["policy"]["allowed"] is True and intent["body"].startswith("Hi ana.lopez,")
    assert intent["event_id"] == event["id"] and intent["transport_ref"].startswith("simulated-")

    (contact,) = trace["contacts"]
    assert (contact["stage"], contact["synthetic"], contact["event_count"]) == ("lead", True, 1)
    assert contact["first_event_id"] == event["id"] == contact["last_event_id"]
    assert contact["platform_user_id"] == "ig-user-1"

    (handoff,) = trace["handoffs"]
    assert (handoff["status"], handoff["reason"], handoff["contact_id"]) == ("open", "price_inquiry", contact["id"])
    assert intent["contact_id"] == contact["id"]

    actions = [e["action"] for e in trace["audit_events"]]
    for expected in ("conversation.event_received", "conversation.lead_created",
                     "conversation.reply_intended", "conversation.handoff_queued"):
        assert expected in actions, actions
    for entry in trace["audit_events"]:
        if entry["action"].startswith("conversation."):
            assert entry["data"]["post_id"] == "post-1" and entry["data"]["external_event_id"] == "evt-1"
            if entry["action"] != "conversation.event_received":  # that one is written before the run
                assert entry["data"]["event_id"] == event["id"]

    assert scalar(owner_engine, "SELECT count(*) FROM usage_events WHERE job_id = :j", j=event["job_id"]) >= 1
    assert scalar(owner_engine, "SELECT kind FROM jobs WHERE id = :j", j=event["job_id"]) == "conversation_flow"


def test_the_event_list_shows_the_processed_event(alice, ids, done):
    items = alice.get(events_url(ids, suffix="/conversation-events")).json()["items"]
    assert [i["id"] for i in items] == [done["id"]] and items[0]["outcome"] == "reply_intended"
    assert alice.get(events_url(ids, suffix="/conversation-events?limit=0")).status_code == 422


# --- idempotency ------------------------------------------------------------------


def test_the_same_event_twice_is_one_event(alice, ids, owner_engine, done):
    before = counts(owner_engine)
    again = post(alice, ids, comment())
    assert again.status_code == 200
    body = again.json()
    assert body["duplicate"] is True and body["id"] == done["id"] and body["job_id"] == done["job_id"]
    assert counts(owner_engine) == before
    assert before == {"conversation_events": 1, "contacts": 1, "reply_intents": 1, "handoffs": 1, "jobs": 1}
    assert scalar(owner_engine, "SELECT count(*) FROM jobs WHERE kind = 'conversation_flow'") == 1
    assert [a["action"] for a in conversation_audit(owner_engine)].count("conversation.event_duplicate") == 1


def test_the_same_comment_under_another_event_id_is_a_duplicate(alice, ids, owner_engine, done):
    before = counts(owner_engine)
    again = post(alice, ids, comment(external_event_id="evt-other"))
    assert again.status_code == 200 and again.json()["duplicate"] is True and again.json()["id"] == done["id"]
    assert counts(owner_engine) == before


# --- policy denial ----------------------------------------------------------------


@pytest.mark.parametrize("eligibility,reason", [
    ({**OK, "messaging_enabled": False}, "messaging_not_enabled"),
    ({**OK, "comment_age_hours": 200}, "comment_too_old"),
    ({**OK, "commenter_is_account": True}, "self_comment"),
])
def test_a_denied_reply_is_not_stored_but_lead_and_handoff_are(
    eligibility, reason, alice, ids, owner_engine, settings, worker_engine
):
    event = post(alice, ids, comment(eligibility=eligibility)).json()
    run_worker(settings, worker_engine)
    trace = alice.get(trace_url(ids, event["id"])).json()
    assert trace["reply_intents"] == []
    assert trace["event"]["outcome"] == "reply_denied" and trace["event"]["denial_reason"] == reason
    assert trace["policy"]["allowed"] is False and trace["policy"]["reason"] == reason
    assert len(trace["contacts"]) == 1 and len(trace["handoffs"]) == 1
    assert scalar(owner_engine, "SELECT count(*) FROM reply_intents") == 0
    denied = [a for a in conversation_audit(owner_engine) if a["action"] == "conversation.reply_denied"]
    assert len(denied) == 1 and denied[0]["data"]["reason"] == reason
    assert denied[0]["data"]["event_id"] == event["id"]
    assert "conversation.reply_intended" not in [a["action"] for a in conversation_audit(owner_engine)]


def test_no_keyword_means_no_match_and_no_records(alice, ids, owner_engine, settings, worker_engine):
    event = post(alice, ids, comment(text="Lovely photo!")).json()
    run_worker(settings, worker_engine)
    trace = alice.get(trace_url(ids, event["id"])).json()
    assert trace["event"]["outcome"] == "no_match" and trace["job"]["status"] == "succeeded"
    assert (trace["reply_intents"], trace["contacts"], trace["handoffs"]) == ([], [], [])
    assert counts(owner_engine) == {"conversation_events": 1, "contacts": 0, "reply_intents": 0,
                                    "handoffs": 0, "jobs": 1}


def test_a_second_comment_by_the_same_author_updates_the_lead(alice, ids, owner_engine, settings, worker_engine):
    first = post(alice, ids, comment(1)).json()
    run_worker(settings, worker_engine)
    second = post(alice, ids, comment(2, text="and the price of the large one?")).json()
    assert second["id"] != first["id"]
    run_worker(settings, worker_engine)

    assert scalar(owner_engine, "SELECT count(*) FROM contacts") == 1
    with owner_engine.connect() as conn:
        contact = conn.execute(text("SELECT * FROM contacts")).mappings().one()
    assert contact["event_count"] == 2
    assert str(contact["first_event_id"]) == first["id"] and str(contact["last_event_id"]) == second["id"]
    assert scalar(owner_engine, "SELECT count(*) FROM handoffs") == 2
    assert scalar(owner_engine, "SELECT count(DISTINCT event_id) FROM handoffs") == 2
    assert scalar(owner_engine, "SELECT count(*) FROM reply_intents") == 2
    actions = [a["action"] for a in conversation_audit(owner_engine)]
    assert actions.count("conversation.lead_created") == 1 and actions.count("conversation.lead_updated") == 1
    trace = alice.get(trace_url(ids, second["id"])).json()
    assert trace["contacts"][0]["event_count"] == 2


# --- tenant isolation -------------------------------------------------------------


def test_another_tenant_cannot_use_or_see_the_events(alice, bob, ids, owner_engine, done):
    before = counts(owner_engine)
    assert post(bob, ids, comment(5), org="org_b", brand="brand_a").status_code == 404
    assert post(bob, ids, comment(5), org="org_a", brand="brand_a").status_code == 404
    assert counts(owner_engine) == before
    for org in ("org_a", "org_b"):
        response = bob.get(trace_url(ids, done["id"], org))
        assert response.status_code == 404 and "ana.lopez" not in response.text
    assert bob.get(events_url(ids, "org_b", "brand_a", "/conversation-events")).status_code == 404
    assert bob.get(events_url(ids, "org_a", "brand_a", "/conversation-events")).status_code == 404
    assert bob.get(events_url(ids, "org_b", "brand_b", "/conversation-events")).json()["items"] == []


def test_every_conversation_row_belongs_to_the_tenant_that_made_it(alice, bob, ids, owner_engine, settings, worker_engine):
    post(alice, ids, comment(1))
    run_worker(settings, worker_engine)
    # Bob uses the very same ids in his own organization: not a duplicate.
    own = post(bob, ids, comment(1), org="org_b", brand="brand_b")
    assert own.status_code == 201 and own.json()["duplicate"] is False
    run_worker(settings, worker_engine)

    org_a, org_b = str(ids["org_a"]), str(ids["org_b"])
    for table in ("conversation_events", "contacts", "reply_intents", "handoffs"):
        with owner_engine.connect() as conn:
            rows = [str(o) for o in conn.execute(text(f"SELECT organization_id FROM {table}")).scalars()]
        assert sorted(rows) == sorted([org_a, org_b]), table
    for entry in conversation_audit(owner_engine):
        assert str(entry["organization_id"]) in (org_a, org_b)
    # Rows are tied to the right org through their event.
    assert scalar(owner_engine, "SELECT count(*) FROM reply_intents r JOIN conversation_events e"
                  " ON e.id = r.event_id WHERE e.organization_id <> r.organization_id") == 0
    assert scalar(owner_engine, "SELECT count(*) FROM contacts c JOIN brands b ON b.id = c.brand_id"
                  " WHERE b.organization_id <> c.organization_id") == 0
    assert len(alice.get(events_url(ids, "org_a", "brand_a", "/conversation-events")).json()["items"]) == 1
    assert len(bob.get(events_url(ids, "org_b", "brand_b", "/conversation-events")).json()["items"]) == 1
    only_a = {a["organization_id"] for a in conversation_audit(owner_engine)
              if a["data"].get("external_event_id") == "evt-1"}
    assert only_a == {ids["org_a"], ids["org_b"]}


def test_a_brand_of_another_organization_is_not_found(alice, ids, owner_engine):
    assert post(alice, ids, comment(), brand="brand_b").status_code == 404
    assert alice.post(events_url(ids, "org_a", "brand_a").replace(str(ids["brand_a"]), str(uuid.uuid4())),
                      json=comment()).status_code == 404
    assert counts(owner_engine)["conversation_events"] == 0


# --- permissions ------------------------------------------------------------------


def test_a_viewer_can_neither_read_nor_simulate(app, ids, done, owner_engine):
    viewer = ApiClient(app, "viewer@aurora.test")
    before = counts(owner_engine)
    assert post(viewer, ids, comment(3)).status_code == 403
    assert viewer.get(trace_url(ids, done["id"])).status_code == 403
    assert viewer.get(events_url(ids, suffix="/conversation-events")).status_code == 403
    assert counts(owner_engine) == before


def test_an_editor_can_read_and_simulate(app, ids, done):
    editor = ApiClient(app, "editor@aurora.test")
    assert editor.get(trace_url(ids, done["id"])).status_code == 200
    assert post(editor, ids, comment(4)).status_code == 201


def test_role_matrix_for_the_conversation_permissions():
    for role in ("owner", "admin", "editor"):
        assert role_can(role, "conversation:read") and role_can(role, "conversation:simulate")
    assert role_can("reviewer", "conversation:read") and not role_can("reviewer", "conversation:simulate")
    assert not role_can("viewer", "conversation:read") and not role_can("viewer", "conversation:simulate")


# --- request rules ----------------------------------------------------------------


def test_the_job_endpoint_does_not_accept_the_kind(alice, ids, owner_engine):
    response = alice.post(f"/api/v1/orgs/{ids['org_a']}/jobs",
                          json={"kind": "conversation_flow", "brand_id": str(ids["brand_a"])},
                          headers={"Idempotency-Key": uuid.uuid4().hex})
    assert response.status_code == 422
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 0


@pytest.mark.parametrize("mutate", [
    lambda b: b.pop("eligibility"),
    lambda b: b.update(unknown_field="x"),
    lambda b: b["eligibility"].update(extra=1),
    lambda b: b["eligibility"].pop("messaging_enabled"),
    lambda b: b["eligibility"].update(comment_age_hours=-1),
    lambda b: b.update(text=""),
    lambda b: b.update(comment_id="bad id with spaces"),
    lambda b: b.update(author_username="no spaces allowed"),
    lambda b: b.update(external_event_id=""),
])
def test_invalid_bodies_are_422_and_store_nothing(mutate, alice, ids, owner_engine):
    body = comment()
    mutate(body)
    assert post(alice, ids, body).status_code == 422
    assert counts(owner_engine)["conversation_events"] == 0 and counts(owner_engine)["jobs"] == 0


def test_an_unknown_trace_is_404(alice, ids):
    assert alice.get(trace_url(ids, uuid.uuid4())).status_code == 404


# --- worker safety ----------------------------------------------------------------


def _foreign_result(**event_changes) -> dict:
    from glowlabs.conversations.transport import FakeTransport

    event = {
        "id": str(uuid.uuid4()), "platform": "instagram", "kind": "comment", "source": "synthetic",
        "external_event_id": "evt-1", "post_id": "post-1", "comment_id": "cmt-1",
        "author_id": "ig-user-1", "author_username": "ana.lopez", "body": "price?", "eligibility": OK,
    }
    event.update(event_changes)
    return conversation.run_event(event=event, flow_name=conversation.DEFAULT_FLOW, transport=FakeTransport())


@pytest.mark.parametrize("changes", [
    {},                                   # an event id this job does not own
    {"author_id": "someone-else"},        # right event id patched in below, described differently
])
def test_a_result_naming_an_event_the_job_does_not_own_is_not_stored(
    changes, alice, ids, owner_engine, settings, worker_engine, tmp_path
):
    event = post(alice, ids, comment()).json()
    result = _foreign_result(**changes)
    if changes:
        result["event"]["id"] = event["id"]
    command = script(tmp_path, [{"type": "result", "result": result}])
    run_worker(settings, worker_engine, handler_command=command)

    job = job_row(owner_engine, event["job_id"])
    assert job["status"] == "failed" and job["error"]["code"] == "invalid_result"
    after = counts(owner_engine)
    assert (after["contacts"], after["reply_intents"], after["handoffs"]) == (0, 0, 0)
    assert scalar(owner_engine, "SELECT count(*) FROM job_results WHERE job_id = :j", j=event["job_id"]) == 0
    assert scalar(owner_engine, "SELECT outcome FROM conversation_events WHERE id = :e", e=event["id"]) is None
    assert not [a for a in conversation_audit(owner_engine)
                if a["action"] in ("conversation.lead_created", "conversation.reply_intended",
                                   "conversation.handoff_queued")]


def test_a_tampered_result_is_refused_before_anything_is_stored(
    alice, ids, owner_engine, settings, worker_engine, tmp_path
):
    event = post(alice, ids, comment()).json()
    result = _foreign_result()
    result["event"]["id"] = event["id"]
    result["reply"]["transport"] = "meta"
    run_worker(settings, worker_engine, handler_command=script(tmp_path, [{"type": "result", "result": result}]))
    job = job_row(owner_engine, event["job_id"])
    assert job["status"] == "failed" and job["error"]["code"] == "invalid_result"
    assert counts(owner_engine)["reply_intents"] == 0 and counts(owner_engine)["contacts"] == 0
    assert scalar(owner_engine, "SELECT count(*) FROM job_results") == 0
