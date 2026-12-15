"""A client connection link never silently replaces a usable connection to
another account: the authorization waits for the agency's approval. Renewal
of the same account stays immediate. Built-in Meta mock, real worker."""

import threading

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from conftest import ApiClient, scalar
from glowlabs.db.engine import tenant_tx
from test_instagram_client_link import browser, client_connect, create_link, links, result, start_link
from test_instagram_connection_api import (
    audit, base, callback, connect, count, rows, run_worker, start_sync, status,
)

PENDING = "/pending-replacement"


def pending_of(client, ids, **kw):
    return status(client, ids, **kw)["pending_replacement"]


def decide(client, ids, replacement_id, verb, expect=200, **kw):
    response = client.post(base(ids, **kw) + f"{PENDING}/{replacement_id}/{verb}")
    assert response.status_code == expect, response.text
    return response.json() if expect == 200 else response.json()["error"]["code"]


def connected_with_media(malice, ids, settings, worker_engine):
    connect(malice, ids, settings)
    start_sync(malice, ids)
    run_worker(settings, worker_engine)
    assert status(malice, ids)["username"] == "cafe.lumen.demo"


def awaiting(malice, meta_app, ids, settings, code="mock-code-history"):
    token, _ = create_link(malice, ids)
    client, state, word = client_connect(meta_app, token, settings, code=code)
    assert word == "awaiting_approval"
    return client, state, pending_of(malice, ids)


def ciphertext_hex(owner_engine) -> str:
    return scalar(owner_engine, "SELECT encode(token_ciphertext, 'hex') FROM instagram_pending_replacements")


def test_first_connection_through_a_link_is_immediate(malice, meta_app, ids, meta_settings, owner_engine):
    token, _ = create_link(malice, ids)
    assert client_connect(meta_app, token, meta_settings)[2] == "connected"
    assert count(owner_engine, "instagram_pending_replacements") == 0
    with owner_engine.begin() as conn:  # a disconnected connection counts as none
        conn.execute(text("UPDATE instagram_connections SET status = 'disconnected', token_ciphertext = NULL"))
    token, _ = create_link(malice, ids)
    assert client_connect(meta_app, token, meta_settings, code="mock-code-history")[2] == "connected"
    assert status(malice, ids)["username"] == "cafe.lumen.archive"


def test_same_account_renewal_is_immediate_and_keeps_media(
        malice, meta_app, ids, meta_settings, owner_engine, worker_engine):
    connected_with_media(malice, ids, meta_settings, worker_engine)
    before = scalar(owner_engine, "SELECT connected_at FROM instagram_connections")
    token, _ = create_link(malice, ids)
    assert client_connect(meta_app, token, meta_settings)[2] == "connected"
    assert count(owner_engine, "instagram_media") == 3 and count(owner_engine, "instagram_pending_replacements") == 0
    assert scalar(owner_engine, "SELECT connected_at FROM instagram_connections") > before
    assert '"renewal": true' in audit(owner_engine, "instagram.connected")[-1]["data"]


def test_another_account_waits_and_changes_nothing(
        malice, meta_app, ids, meta_settings, owner_engine, worker_engine, app_engine):
    connected_with_media(malice, ids, meta_settings, worker_engine)
    snapshot = rows(owner_engine, "SELECT * FROM instagram_connections") + rows(
        owner_engine, "SELECT id, metrics FROM instagram_media ORDER BY id")
    client, _state, pending = awaiting(malice, meta_app, ids, meta_settings)
    assert rows(owner_engine, "SELECT * FROM instagram_connections") + rows(
        owner_engine, "SELECT id, metrics FROM instagram_media ORDER BY id") == snapshot
    assert pending["proposed_accounts"] == [{"id": "17840000000000003", "username": "cafe.lumen.archive"}]
    assert (pending["current_username"], pending["current_status"], pending["needs_account_choice"]) == (
        "cafe.lumen.demo", "connected", False)
    assert (pending["media_to_delete"], pending["imports_to_delete"]) == (3, 0)
    assert pending["invitation_id"] == links(malice, ids)[0]["id"] and links(malice, ids)[0]["status"] == "used"
    shown = result(client)
    assert (shown["outcome"], shown["username"], shown["connection_status"]) == (
        "awaiting_approval", "cafe.lumen.archive", None)
    assert result(browser(meta_app)) == {"outcome": "none"}
    viewer = ApiClient(meta_app, "viewer@aurora.test")
    assert pending_of(viewer, ids) is None
    assert decide(viewer, ids, pending["id"], "approve", expect=403) == "forbidden"
    # The API's role cannot read the token, and it appears nowhere.
    with pytest.raises(ProgrammingError, match="permission denied"), \
            tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
        conn.execute(text("SELECT token_ciphertext FROM instagram_pending_replacements"))
    secret = ciphertext_hex(owner_engine)
    everything = repr(rows(owner_engine, "SELECT * FROM audit_events")) + malice.get(base(ids)).text \
        + client.get("/api/v1/meta/client-link/result").text + malice.get(base(ids) + "/invitations").text
    for value in (secret, "mock-token"):
        assert value not in everything
    (entry,) = audit(owner_engine, "instagram.replacement_requested")
    assert '"outcome": "awaiting_approval"' in entry["data"]


def test_approve_applies_it_and_deletes_the_old_accounts_data(
        malice, meta_app, ids, meta_settings, owner_engine, worker_engine):
    connected_with_media(malice, ids, meta_settings, worker_engine)
    client, state, pending = awaiting(malice, meta_app, ids, meta_settings)
    body = decide(malice, ids, pending["id"], "approve")
    assert (body["status"], body["username"], body["connected_via_invitation"]) == (
        "connected", "cafe.lumen.archive", True)
    assert body["pending_replacement"] is None
    assert count(owner_engine, "instagram_media") == 0 and count(owner_engine, "instagram_pending_replacements") == 0
    assert scalar(owner_engine, "SELECT connected_by FROM instagram_connections") == \
        ids["users"]["owner@aurora.test"]
    assert scalar(owner_engine, "SELECT token_ciphertext IS NOT NULL FROM instagram_connections") is True
    (entry,) = audit(owner_engine, "instagram.replacement_approved")
    assert '"media_deleted": 3' in entry["data"]
    assert scalar(owner_engine, "SELECT actor_label FROM audit_events WHERE action = 'instagram.replacement_approved'"
                  ) == "owner@aurora.test"
    shown = result(client)
    assert (shown["outcome"], shown["username"]) == ("connected", "cafe.lumen.archive")
    # The new token works: a sync reads the new account (its latest 25).
    start_sync(malice, ids)
    run_worker(meta_settings, worker_engine)
    assert count(owner_engine, "instagram_media") == 25
    # Replayed callback and repeated decisions change nothing.
    assert callback(client, state, code="mock-code-history").headers["location"].endswith("invalid_state")
    assert decide(malice, ids, pending["id"], "approve", expect=409) == "replacement_not_pending"
    assert decide(malice, ids, pending["id"], "reject", expect=409) == "replacement_not_pending"


def test_approving_several_accounts_leads_to_the_account_choice(malice, meta_app, ids, meta_settings, owner_engine):
    connect(malice, ids, meta_settings)
    client, _state, pending = awaiting(malice, meta_app, ids, meta_settings, code="mock-code-two")
    assert pending["needs_account_choice"] is True and len(pending["proposed_accounts"]) == 2
    assert result(client)["accounts"] == ["cafe.lumen.demo", "cafe.lumen.eventos"]
    assert decide(malice, ids, pending["id"], "approve")["status"] == "needs_account_choice"
    assert result(client)["outcome"] == "choose_account"


def test_reject_deletes_it_with_its_token(malice, meta_app, ids, meta_settings, owner_engine, worker_engine):
    connected_with_media(malice, ids, meta_settings, worker_engine)
    before = rows(owner_engine, "SELECT * FROM instagram_connections")
    client, state, pending = awaiting(malice, meta_app, ids, meta_settings)
    body = decide(malice, ids, pending["id"], "reject")
    assert body["username"] == "cafe.lumen.demo" and body["pending_replacement"] is None
    assert count(owner_engine, "instagram_pending_replacements") == 0
    assert rows(owner_engine, "SELECT * FROM instagram_connections") == before
    assert count(owner_engine, "instagram_media") == 3
    assert len(audit(owner_engine, "instagram.replacement_rejected")) == 1
    assert result(client)["outcome"] == "not_approved"
    assert callback(client, state, code="mock-code-history").headers["location"].endswith("invalid_state")
    assert decide(malice, ids, pending["id"], "approve", expect=409) == "replacement_not_pending"


def test_an_expired_replacement_cannot_be_approved_and_is_purged(malice, meta_app, ids, meta_settings, owner_engine):
    connect(malice, ids, meta_settings)
    client, _state, pending = awaiting(malice, meta_app, ids, meta_settings)
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE instagram_pending_replacements SET requested_at = now() - interval '4 days',"
                          " expires_at = now() - interval '1 hour'"))
    assert decide(malice, ids, pending["id"], "approve", expect=409) == "replacement_expired"
    with tenant_tx(malice.http.app.state.engine, org_id=ids["org_a"]) as conn:  # SQL refuses it too
        assert conn.execute(text("SELECT instagram_replacement_apply(:r, :b, NULL)"),
                            {"r": pending["id"], "b": ids["brand_a"]}).scalar() is None
    assert pending_of(malice, ids) is None  # purged when looked at
    assert count(owner_engine, "instagram_pending_replacements") == 0
    assert len(audit(owner_engine, "instagram.replacement_expired")) == 1
    assert status(malice, ids)["username"] == "cafe.lumen.demo"
    assert result(client)["outcome"] == "not_approved"


def test_a_newer_replacement_supersedes_the_older(malice, meta_app, ids, meta_settings, owner_engine):
    connect(malice, ids, meta_settings)
    first_client, _s, first = awaiting(malice, meta_app, ids, meta_settings)
    _c, _s2, second = awaiting(malice, meta_app, ids, meta_settings, code="mock-code-two")
    assert first["id"] != second["id"] and count(owner_engine, "instagram_pending_replacements") == 1
    assert '"reason": "superseded"' in audit(owner_engine, "instagram.replacement_discarded")[0]["data"]
    assert decide(malice, ids, first["id"], "approve", expect=409) == "replacement_not_pending"
    assert result(first_client)["outcome"] == "not_approved"
    assert decide(malice, ids, second["id"], "approve")["status"] == "needs_account_choice"


def test_approve_is_refused_when_the_connection_changed_or_an_import_runs(
        malice, meta_app, ids, meta_settings, owner_engine):
    connect(malice, ids, meta_settings, code="mock-code-history")
    _client, _state, pending = awaiting(malice, meta_app, ids, meta_settings, code="mock-code-ok")
    assert malice.post(base(ids) + "/history", json={}).status_code == 201
    assert decide(malice, ids, pending["id"], "approve", expect=409) == "instagram_import_active"
    assert malice.post(base(ids) + "/history/cancel").status_code == 200
    with owner_engine.begin() as conn:  # e.g. the worker found the token refused meanwhile
        conn.execute(text("UPDATE instagram_connections SET status = 'reauthorization_required',"
                          " token_ciphertext = NULL"))
    before = rows(owner_engine, "SELECT * FROM instagram_connections")
    assert decide(malice, ids, pending["id"], "approve", expect=409) == "connection_changed"
    assert rows(owner_engine, "SELECT * FROM instagram_connections") == before
    assert count(owner_engine, "instagram_pending_replacements") == 1  # nothing half-applied
    assert decide(malice, ids, pending["id"], "reject")["status"] == "reauthorization_required"


def test_a_members_own_authorization_discards_it_and_revokes_pending_links(
        malice, meta_app, ids, meta_settings, owner_engine):
    connect(malice, ids, meta_settings)
    _client, _state, pending = awaiting(malice, meta_app, ids, meta_settings)
    token, _ = create_link(malice, ids)
    open_state = start_link(browser(meta_app), token)
    connect(malice, ids, meta_settings, code="mock-code-basic")
    assert count(owner_engine, "instagram_pending_replacements") == 0
    assert '"reason": "member_authorized"' in audit(owner_engine, "instagram.replacement_discarded")[0]["data"]
    assert [link["status"] for link in links(malice, ids)] == ["revoked", "used"]
    entry = audit(owner_engine, "instagram.connected")[-1]["data"]
    assert '"invitations_revoked": 1' in entry and '"replacement_discarded": true' in entry
    assert scalar(owner_engine, "SELECT outcome FROM instagram_invitation_states WHERE consumed_at IS NOT NULL"
                  " AND outcome = 'link_revoked'") == "link_revoked"
    assert open_state


def test_disconnect_discards_it(malice, meta_app, ids, meta_settings, owner_engine):
    connect(malice, ids, meta_settings)
    awaiting(malice, meta_app, ids, meta_settings)
    assert malice.post(base(ids) + "/disconnect").status_code == 200
    assert count(owner_engine, "instagram_pending_replacements") == 0
    assert '"replacement_discarded": true' in audit(owner_engine, "instagram.disconnected")[0]["data"]


def test_tenants_cannot_see_or_decide_it(malice, mbob, meta_app, ids, meta_settings, owner_engine, app_engine):
    connect(malice, ids, meta_settings)
    _client, _state, pending = awaiting(malice, meta_app, ids, meta_settings)
    rid = pending["id"]
    for verb in ("approve", "reject"):
        assert decide(mbob, ids, rid, verb, expect=404, org="org_b") == "brand_not_found"
        assert decide(mbob, ids, rid, verb, expect=409, org="org_b", brand="brand_b") == "replacement_not_pending"
    assert pending_of(mbob, ids, org="org_b", brand="brand_b") is None
    # Row-level security and the function's own tenant check, at SQL level.
    with tenant_tx(app_engine, org_id=ids["org_b"]) as conn:
        assert conn.execute(text("SELECT count(*) FROM instagram_pending_replacements")).scalar() == 0
        for brand in (ids["brand_a"], ids["brand_b"]):
            assert conn.execute(text("SELECT instagram_replacement_apply(:r, :b, NULL)"),
                                {"r": rid, "b": brand}).scalar() is None
        assert conn.execute(text("DELETE FROM instagram_pending_replacements")).rowcount == 0
    with app_engine.begin() as conn:  # no tenant context at all
        assert conn.execute(text("SELECT instagram_replacement_apply(:r, :b, NULL)"),
                            {"r": rid, "b": ids["brand_a"]}).scalar() is None
    assert count(owner_engine, "instagram_pending_replacements") == 1
    assert status(malice, ids)["username"] == "cafe.lumen.demo"


def _gate(owner_engine, brand_id):
    """Hold the brand's lock so that requests started now arrive together."""
    conn = owner_engine.connect()
    tx = conn.begin()
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('instagram-brand:' || :b, 0))"),
                 {"b": str(brand_id)})
    return conn, tx


def _race(owner_engine, brand_id, calls):
    results: list = [None] * len(calls)

    def run(index, call):
        results[index] = call()

    conn, tx = _gate(owner_engine, brand_id)
    threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    for thread in threads:
        thread.start()
    threading.Event().wait(0.5)
    tx.commit()
    conn.close()
    for thread in threads:
        thread.join(timeout=30)
    return results


@pytest.mark.parametrize("verbs", [("approve", "approve"), ("approve", "reject"), ("reject", "approve")])
def test_concurrent_decisions_apply_exactly_one(verbs, meta_app, ids, meta_settings, owner_engine, worker_engine):
    malice = ApiClient(meta_app, "owner@aurora.test")
    connected_with_media(malice, ids, meta_settings, worker_engine)
    _client, _state, pending = awaiting(malice, meta_app, ids, meta_settings)
    members = [ApiClient(meta_app, "owner@aurora.test"), ApiClient(meta_app, "owner@aurora.test")]
    calls = [lambda m=m, v=v: m.post(base(ids) + f"{PENDING}/{pending['id']}/{v}")
             for m, v in zip(members, verbs, strict=True)]
    responses = _race(owner_engine, ids["brand_a"], calls)
    codes = sorted(r.status_code for r in responses)
    assert codes == [200, 409], [r.text for r in responses]
    assert {r.json()["error"]["code"] for r in responses if r.status_code == 409} == {"replacement_not_pending"}
    winner = verbs[[r.status_code for r in responses].index(200)]
    assert count(owner_engine, "instagram_pending_replacements") == 0
    username = scalar(owner_engine, "SELECT username FROM instagram_connections")
    media = count(owner_engine, "instagram_media")
    assert (username, media) == (("cafe.lumen.archive", 0) if winner == "approve" else ("cafe.lumen.demo", 3))
    decided = audit(owner_engine, "instagram.replacement_approved") + audit(owner_engine, "instagram.replacement_rejected")
    assert len(decided) == 1
