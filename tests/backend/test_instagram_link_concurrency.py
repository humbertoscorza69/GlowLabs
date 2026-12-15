"""Replay, concurrent redemption and tenant isolation of client connection
links, with real concurrency: threads, separate test clients, separate
database connections. The mock's code exchange is slowed so that requests
really overlap."""

import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from conftest import ApiClient, scalar
from glowlabs.db.engine import tenant_tx
from glowlabs.integrations.meta.mock import MockMeta
from test_instagram_client_link import LINK, browser, client_connect, create_link, links, outcome, start_link
from test_instagram_connection_api import audit, base, callback, connect, count, rows, start, status


@pytest.fixture
def slow_exchange(monkeypatch):
    original = MockMeta.exchange_code

    def slow(self, code):
        time.sleep(0.4)
        return original(self, code)

    monkeypatch.setattr(MockMeta, "exchange_code", slow)


def together(*calls):
    """Run the calls at the same moment, one thread each; their results."""
    results: list = [None] * len(calls)
    errors: list = []
    barrier = threading.Barrier(len(calls))

    def run(index, call):
        barrier.wait()
        try:
            results[index] = call()
        except Exception as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert not errors, errors
    return results


def word(response, settings):
    return outcome(response, settings)


# --- 1. replay ----------------------------------------------------------------------------------


def test_replays_change_nothing(malice, meta_app, ids, meta_settings, owner_engine):
    token, _ = create_link(malice, ids)
    first, second = browser(meta_app), browser(meta_app)
    s1, s2 = start_link(first, token), start_link(second, token)
    assert word(callback(first, s1, code="mock-code-ok"), meta_settings) == "connected"
    snapshot = rows(owner_engine, "SELECT * FROM instagram_connections") + rows(
        owner_engine, "SELECT * FROM instagram_invitations")
    # The same state twice, and the same code through the link's other state.
    assert word(callback(first, s1, code="mock-code-ok"), meta_settings) == "invalid_state"
    assert word(callback(second, s2, code="mock-code-ok"), meta_settings) == "link_used"
    assert word(callback(browser(meta_app), s2, code="mock-code-ok"), meta_settings) == "invalid_state"
    assert scalar(owner_engine, "SELECT outcome FROM instagram_invitation_states WHERE id <> ("
                  "SELECT id FROM instagram_invitation_states WHERE outcome = 'connected')") == "link_used"
    # The used link started again.
    assert start_link(browser(meta_app), token, expect=409) == "invitation_used"
    assert rows(owner_engine, "SELECT * FROM instagram_connections") + rows(
        owner_engine, "SELECT * FROM instagram_invitations") == snapshot
    assert len(audit(owner_engine, "instagram.connected")) == 1


# --- 2. concurrent redemption --------------------------------------------------------------------


def test_two_browsers_redeem_one_link_at_once(slow_exchange, malice, meta_app, ids, meta_settings, owner_engine):
    token, _ = create_link(malice, ids)
    a, b = browser(meta_app), browser(meta_app)
    sa, sb = start_link(a, token), start_link(b, token)
    responses = together(lambda: callback(a, sa, code="mock-code-ok"),
                         lambda: callback(b, sb, code="mock-code-ok"))
    assert sorted(word(r, meta_settings) for r in responses) == ["connected", "link_used"]
    assert count(owner_engine, "instagram_connections") == 1
    assert len(audit(owner_engine, "instagram.connected")) == 1
    assert links(malice, ids)[0]["status"] == "used"


def test_two_browsers_at_once_over_an_existing_connection(
        slow_exchange, malice, meta_app, ids, meta_settings, owner_engine):
    connect(malice, ids, meta_settings)
    token, _ = create_link(malice, ids)
    a, b = browser(meta_app), browser(meta_app)
    sa, sb = start_link(a, token), start_link(b, token)
    responses = together(lambda: callback(a, sa, code="mock-code-history"),
                         lambda: callback(b, sb, code="mock-code-two"))
    assert sorted(word(r, meta_settings) for r in responses) == ["awaiting_approval", "link_used"]
    assert count(owner_engine, "instagram_pending_replacements") == 1
    assert len(audit(owner_engine, "instagram.replacement_requested")) == 1
    assert status(malice, ids)["username"] == "cafe.lumen.demo"


def test_the_same_state_twice_in_parallel(slow_exchange, malice, meta_app, ids, meta_settings, owner_engine):
    token, _ = create_link(malice, ids)
    a = browser(meta_app)
    state = start_link(a, token)
    twin = TestClient(meta_app)
    twin.cookies.set("glowlabs_connect", a.cookies.get("glowlabs_connect"), path="/api/v1/meta")
    responses = together(lambda: callback(a, state, code="mock-code-ok"),
                         lambda: callback(twin, state, code="mock-code-ok"))
    assert sorted(word(r, meta_settings) for r in responses) == ["connected", "invalid_state"]
    assert count(owner_engine, "instagram_connections") == 1
    assert len(audit(owner_engine, "instagram.connected")) == 1


def test_two_tabs_of_one_link_do_not_deadlock(slow_exchange, malice, meta_app, ids, meta_settings, owner_engine):
    """Review finding 1: the second callback used to burn its state, wait on
    the link while the first swept that same state: deadlock, raw 500."""
    for _ in range(3):
        with owner_engine.begin() as conn:
            conn.execute(text("DELETE FROM instagram_connections"))
        token, _ = create_link(malice, ids)
        tab = browser(meta_app)
        s1, s2 = start_link(tab, token), start_link(tab, token)
        other = TestClient(meta_app)
        other.cookies.set("glowlabs_connect", tab.cookies.get("glowlabs_connect"), path="/api/v1/meta")
        responses = together(lambda: callback(tab, s1, code="mock-code-ok"),
                             lambda: callback(other, s2, code="mock-code-ok"))
        assert [r.status_code for r in responses] == [303, 303]
        assert sorted(word(r, meta_settings) for r in responses) == ["connected", "link_used"]


def test_member_and_client_connect_an_unconnected_brand_at_once(
        slow_exchange, malice, meta_app, ids, meta_settings, owner_engine):
    """Review finding 10: both used to INSERT the connection; one died with
    a unique violation (500) and its state's burn was undone."""
    member_state = start(malice, ids)
    token, _ = create_link(malice, ids)
    client = browser(meta_app)
    client_state = start_link(client, token)
    member, visitor = together(lambda: callback(malice, member_state, code="mock-code-ok"),
                               lambda: callback(client, client_state, code="mock-code-ok"))
    assert member.status_code == 303 and visitor.status_code == 303
    assert member.headers["location"].endswith("instagram=connected")
    assert word(visitor, meta_settings) in ("connected", "link_revoked")
    assert count(owner_engine, "instagram_connections") == 1
    assert scalar(owner_engine, "SELECT count(*) FROM meta_oauth_states WHERE consumed_at IS NULL") == 0


def test_concurrent_link_creation_respects_the_cap(meta_app, ids, owner_engine):
    """Review finding 5: the pending-link count was not locked."""
    members = [ApiClient(meta_app, "owner@aurora.test") for _ in range(8)]
    responses = together(*[lambda m=m: m.post(base(ids) + "/invitations", json={}) for m in members])
    assert sorted(r.status_code for r in responses) == [201] * 5 + [409] * 3
    assert count(owner_engine, "instagram_invitations") == 5


def test_concurrent_starts_respect_the_per_link_cap(malice, meta_settings, app_engine, ids, owner_engine):
    from glowlabs.api.app import create_app

    app = create_app(meta_settings.model_copy(update={"client_link_starts_per_hour": 3}), app_engine)
    token, _ = create_link(malice, ids)
    clients = [TestClient(app) for _ in range(8)]
    responses = together(*[lambda c=c: c.post(LINK + "/start", json={"token": token}) for c in clients])
    assert sorted(r.status_code for r in responses) == [200] * 3 + [429] * 5
    assert count(owner_engine, "instagram_invitation_states") == 3


# --- 3. tenants ---------------------------------------------------------------------------------------


def test_a_state_of_one_organizations_link_completes_only_that_link(
        malice, mbob, meta_app, ids, meta_settings, owner_engine):
    token_a, _ = create_link(malice, ids)
    created_b = mbob.post(base(ids, org="org_b", brand="brand_b") + "/invitations", json={}).json()
    client = browser(meta_app)
    assert client_connect(meta_app, token_a, meta_settings)[2] == "connected"
    assert status(mbob, ids, org="org_b", brand="brand_b")["status"] == "not_connected"
    (link_b,) = mbob.get(base(ids, org="org_b", brand="brand_b") + "/invitations").json()["items"]
    assert link_b["id"] == created_b["id"] and link_b["status"] == "pending"
    assert {r["organization_id"] for r in rows(owner_engine, "SELECT organization_id FROM instagram_connections")} \
        == {ids["org_a"]}
    assert client.get(LINK + "/result").json() == {"outcome": "none"}


def test_lookup_functions_leak_nothing(app_engine, malice, meta_app, ids, meta_settings):
    token, _ = create_link(malice, ids)
    state = start_link(browser(meta_app), token)
    with tenant_tx(app_engine, org_id=ids["org_b"]) as conn:
        for function in ("instagram_invitation_find", "instagram_client_state_find",
                         "instagram_client_result_find"):
            assert conn.execute(text(f"SELECT count(*) FROM {function}(:d)"), {"d": "0" * 64}).scalar() == 0
        # Org B's context still cannot read A's rows directly.
        for table in ("instagram_invitations", "instagram_invitation_states", "instagram_connections"):
            assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0
    assert state
