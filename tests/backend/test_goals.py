"""Brand goals: validation, permissions, tenant isolation, optimistic
concurrency and audit trail."""

import threading

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from conftest import scalar
from glowlabs.db.engine import tenant_tx

GOAL = {
    "name": "Grow newsletter sign-ups",
    "goal_type": "leads",
    "metric": "leads",
    "data_source": "web_analytics",
    "unit": "count",
    "baseline_value": "120",
    "target_value": "200",
    "starts_on": "2027-01-01",
    "due_on": "2027-03-31",
}


def _url(ids, org="org_a", brand="brand_a", goal=None, action=None):
    path = f"/api/v1/orgs/{ids[org]}/brands/{ids[brand]}/goals"
    if goal:
        path += f"/{goal}"
    if action:
        path += f"/{action}"
    return path


def _create(client, ids, org="org_a", brand="brand_a", **overrides):
    return client.post(_url(ids, org, brand), json={**GOAL, **overrides})


def _codes(response) -> set[tuple[str, str]]:
    assert response.status_code == 422, response.text
    return {(d["field"], d["code"]) for d in response.json()["error"]["details"]}


def test_create_list_update_archive_with_audit(alice, ids, owner_engine):
    created = _create(alice, ids)
    assert created.status_code == 201, created.text
    goal = created.json()
    assert goal["brand_id"] == str(ids["brand_a"])
    assert goal["organization_id"] == str(ids["org_a"])
    assert (goal["version"], goal["status"], goal["direction"]) == (1, "active", "increase")
    assert goal["baseline_value"] == "120.0000" and goal["target_value"] == "200.0000"

    assert [g["id"] for g in alice.get(_url(ids)).json()["items"]] == [goal["id"]]
    assert alice.get(_url(ids, goal=goal["id"])).json() == goal

    updated = alice.patch(_url(ids, goal=goal["id"]), json={"version": 1, "target_value": "250", "status": "achieved"})
    assert updated.status_code == 200, updated.text
    assert (updated.json()["version"], updated.json()["target_value"]) == (2, "250.0000")

    archived = alice.post(_url(ids, goal=goal["id"], action="archive"), json={"version": 2})
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived" and archived.json()["archived_at"]

    # Archived goals leave the default list and can no longer be changed.
    assert alice.get(_url(ids)).json()["items"] == []
    assert len(alice.get(_url(ids) + "?include_archived=true").json()["items"]) == 1
    frozen = alice.patch(_url(ids, goal=goal["id"]), json={"version": 3, "name": "Changed"})
    assert frozen.status_code == 409 and frozen.json()["error"]["code"] == "goal_archived"

    with owner_engine.connect() as conn:
        actions = conn.execute(
            text("SELECT action FROM audit_events WHERE entity_id = :g ORDER BY created_at"),
            {"g": goal["id"]},
        ).scalars().all()
    assert actions == ["goal.created", "goal.updated", "goal.archived"]


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"due_on": "2026-12-31"}, ("due_on", "due_before_start")),
        ({"due_on": "2027-01-01"}, ("due_on", "due_before_start")),
        ({"due_on": "2040-01-01"}, ("due_on", "timeframe_too_long")),
        ({"target_value": "100"}, ("target_value", "target_must_exceed_baseline")),
        ({"direction": "decrease"}, ("target_value", "target_must_be_below_baseline")),
        ({"baseline_value": None}, ("baseline_value", "baseline_or_reason_required")),
        ({"baseline_null_reason": "not_available"}, ("baseline_null_reason", "reason_only_without_baseline")),
        ({"unit": "currency"}, ("currency", "currency_required")),
        ({"currency": "EUR"}, ("currency", "currency_not_allowed")),
        ({"metric": "custom"}, ("metric_label", "required_for_custom_metric")),
        ({"unit": "percent", "baseline_value": "10", "target_value": "150"}, ("target_value", "percent_out_of_range")),
        # Likes are not sales: outcome goals need outcome metrics and sources.
        ({"goal_type": "sales", "metric": "engagement_rate", "unit": "percent", "baseline_value": "1",
          "target_value": "5"}, ("metric", "metric_not_valid_for_goal_type")),
        ({"metric": "followers"}, ("metric", "metric_not_valid_for_goal_type")),
        ({"data_source": "instagram_insights"}, ("data_source", "source_cannot_measure_metric")),
        ({"goal_type": "sales", "metric": "revenue"}, ("unit", "unit_not_valid_for_metric")),
    ],
)
def test_inconsistent_goals_are_rejected_with_field_codes(alice, ids, owner_engine, overrides, expected):
    assert expected in _codes(_create(alice, ids, **overrides))
    assert scalar(owner_engine, "SELECT count(*) FROM brand_goals") == 0


@pytest.mark.parametrize(
    "overrides",
    [
        {"target_value": "-1"},
        {"target_value": "abc"},
        {"starts_on": "2027-02-30"},
        {"goal_type": "world_domination"},
        {"currency": "eur", "unit": "currency"},
        {"name": ""},
        {"organization_id": "00000000-0000-0000-0000-000000000000"},
        {"brand_id": "00000000-0000-0000-0000-000000000000"},
    ],
)
def test_malformed_values_are_rejected(alice, ids, owner_engine, overrides):
    assert _create(alice, ids, **overrides).status_code == 422
    assert scalar(owner_engine, "SELECT count(*) FROM brand_goals") == 0


def test_unknown_baseline_is_stored_as_null_with_a_reason(alice, ids):
    goal = _create(alice, ids, baseline_value=None, baseline_null_reason="not_measured_yet").json()
    assert goal["baseline_value"] is None and goal["baseline_null_reason"] == "not_measured_yet"


def test_update_is_validated_against_the_merged_goal(alice, ids):
    goal = _create(alice, ids).json()
    path = _url(ids, goal=goal["id"])
    assert ("due_on", "due_before_start") in _codes(alice.patch(path, json={"version": 1, "due_on": "2026-01-01"}))
    assert ("target_value", "missing") in _codes(alice.patch(path, json={"version": 1, "target_value": None}))
    assert ("", "no_changes") in _codes(alice.patch(path, json={"version": 1}))
    assert alice.get(path).json()["version"] == 1


def test_stale_version_cannot_overwrite(alice, client_for, ids):
    goal = _create(alice, ids).json()
    path = _url(ids, goal=goal["id"])
    editor = client_for("editor@aurora.test")
    assert editor.patch(path, json={"version": 1, "name": "Editor's wording"}).status_code == 200
    stale = alice.patch(path, json={"version": 1, "name": "Owner's wording"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "version_conflict"
    assert alice.post(path + "/archive", json={"version": 1}).status_code == 409
    assert alice.get(path).json()["name"] == "Editor's wording"


def test_simultaneous_edits_have_exactly_one_winner(client_for, ids, alice):
    goal = _create(alice, ids).json()
    path = _url(ids, goal=goal["id"])
    clients = [client_for("owner@aurora.test"), client_for("editor@aurora.test")]
    barrier = threading.Barrier(len(clients))
    statuses: list[int] = []

    def edit(client, name):
        barrier.wait()
        statuses.append(client.patch(path, json={"version": 1, "name": name}).status_code)

    threads = [threading.Thread(target=edit, args=(c, f"edit {i}")) for i, c in enumerate(clients)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(statuses) == [200, 409]
    assert alice.get(path).json()["version"] == 2


def test_other_tenant_cannot_read_or_alter_a_goal(alice, bob, ids, owner_engine):
    goal = _create(alice, ids).json()
    attempts = [
        # Tenant A's organization in the path: bob is not a member.
        (bob.get(_url(ids)), "organization_not_found"),
        (bob.get(_url(ids, goal=goal["id"])), "organization_not_found"),
        (bob.patch(_url(ids, goal=goal["id"]), json={"version": 1, "name": "x"}), "organization_not_found"),
        (bob.post(_url(ids, goal=goal["id"], action="archive"), json={"version": 1}), "organization_not_found"),
        # Own organization in the path, tenant A's brand or goal IDs after it.
        (bob.get(_url(ids, "org_b", "brand_a")), "brand_not_found"),
        (bob.get(_url(ids, "org_b", "brand_a", goal["id"])), "goal_not_found"),
        (bob.get(_url(ids, "org_b", "brand_b", goal["id"])), "goal_not_found"),
        (bob.patch(_url(ids, "org_b", "brand_b", goal["id"]), json={"version": 1, "name": "x"}), "goal_not_found"),
        (bob.post(_url(ids, "org_b", "brand_b", goal["id"], "archive"), json={"version": 1}), "goal_not_found"),
        (_create(bob, ids, "org_b", "brand_a"), "brand_not_found"),
        (_create(bob, ids, "org_a", "brand_a"), "organization_not_found"),
    ]
    for response, code in attempts:
        assert response.status_code == 404, response.text
        assert response.json()["error"]["code"] == code
    assert bob.get(_url(ids, "org_b", "brand_b")).json()["items"] == []
    row = alice.get(_url(ids, goal=goal["id"])).json()
    assert (row["name"], row["version"], row["status"]) == (GOAL["name"], 1, "active")
    assert scalar(owner_engine, "SELECT count(*) FROM brand_goals") == 1


def test_goal_is_addressed_through_its_own_brand(alice, ids):
    goal = _create(alice, ids).json()
    other_brand = ids["brands"]["nido-yoga"]
    wrong = f"/api/v1/orgs/{ids['org_a']}/brands/{other_brand}/goals/{goal['id']}"
    assert alice.get(wrong).status_code == 404
    assert alice.patch(wrong, json={"version": 1, "name": "x"}).status_code == 404


def test_database_rejects_a_goal_that_references_another_tenants_brand(ids, owner_engine, app_engine):
    insert = text(
        "INSERT INTO brand_goals (organization_id, brand_id, name, goal_type, metric, data_source,"
        " unit, direction, baseline_null_reason, target_value, starts_on, due_on)"
        " VALUES (:org, :brand, 'x', 'other', 'reach', 'manual', 'count', 'increase',"
        " 'not_available', 10, '2027-01-01', '2027-02-01')"
    )
    # Even the schema owner (no RLS) cannot link tenant A's goal to tenant B's brand.
    with pytest.raises(IntegrityError), owner_engine.begin() as conn:
        conn.execute(insert, {"org": ids["org_a"], "brand": ids["brand_b"]})
    # The application role cannot write a row for a tenant other than the current one.
    with pytest.raises(Exception, match="row-level security"), tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
        conn.execute(insert, {"org": ids["org_b"], "brand": ids["brand_b"]})
    with owner_engine.begin() as conn:
        conn.execute(insert, {"org": ids["org_b"], "brand": ids["brand_b"]})
    with tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
        assert conn.execute(text("SELECT count(*) FROM brand_goals")).scalar() == 0
        assert conn.execute(text("UPDATE brand_goals SET name = 'hijacked'")).rowcount == 0
    with app_engine.connect() as conn:  # no tenant context at all
        assert conn.execute(text("SELECT count(*) FROM brand_goals")).scalar() == 0


def test_database_constraints_mirror_the_api_rules(ids, owner_engine):
    base = {
        "org": ids["org_a"], "brand": ids["brand_a"], "metric": "leads", "source": "crm",
        "unit": "count", "currency": None, "baseline": 1, "reason": None, "target": 2,
        "starts": "2027-01-01", "due": "2027-02-01",
    }
    insert = text(
        "INSERT INTO brand_goals (organization_id, brand_id, name, goal_type, metric, data_source,"
        " unit, currency, direction, baseline_value, baseline_null_reason, target_value, starts_on, due_on)"
        " VALUES (:org, :brand, 'x', 'leads', :metric, :source, :unit, :currency, 'increase',"
        " :baseline, :reason, :target, :starts, :due)"
    )
    for bad in (
        {"source": "instagram_insights"},
        {"due": "2026-12-01"},
        {"target": 1},
        {"baseline": None},
        {"unit": "currency"},
        {"metric": "custom"},
        {"target": -5},
    ):
        with pytest.raises(IntegrityError), owner_engine.begin() as conn:
            conn.execute(insert, {**base, **bad})


def test_roles_are_enforced_for_goals(alice, client_for, ids, owner_engine):
    goal = _create(alice, ids).json()
    viewer = client_for("viewer@aurora.test")
    assert viewer.get(_url(ids)).status_code == 200
    assert viewer.get(_url(ids, goal=goal["id"])).status_code == 200
    for response in (
        _create(viewer, ids),
        viewer.patch(_url(ids, goal=goal["id"]), json={"version": 1, "name": "x"}),
        viewer.post(_url(ids, goal=goal["id"], action="archive"), json={"version": 1}),
    ):
        assert response.status_code == 403 and response.json()["error"]["code"] == "forbidden"
    assert _create(client_for("editor@aurora.test"), ids).status_code == 201
    assert scalar(owner_engine, "SELECT count(*) FROM brand_goals WHERE status = 'active'") == 2
