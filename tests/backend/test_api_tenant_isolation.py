"""Tenant A must not read or modify tenant B's brands, jobs, results or usage
records by changing IDs, paths, bodies or headers."""

import uuid

import pytest
from sqlalchemy import text

from conftest import job_row, scalar, submit
from glowlabs.worker.main import Worker


@pytest.fixture
def bobs_job(bob, ids, settings, worker_engine):
    """A finished job (with result, audit and usage) owned by tenant B."""
    response = submit(bob, ids["org_b"], ids["brand_b"])
    assert response.status_code == 201
    assert Worker(settings, worker_engine).run_once()
    job_id = response.json()["id"]
    assert bob.get(f"/api/v1/orgs/{ids['org_b']}/jobs/{job_id}/result").status_code == 200
    return job_id


def _b_paths(ids, job_id):
    org_b = ids["org_b"]
    return [
        f"/api/v1/orgs/{org_b}/brands",
        f"/api/v1/orgs/{org_b}/brands/{ids['brand_b']}",
        f"/api/v1/orgs/{org_b}/jobs",
        f"/api/v1/orgs/{org_b}/jobs/{job_id}",
        f"/api/v1/orgs/{org_b}/jobs/{job_id}/result",
        f"/api/v1/orgs/{org_b}/jobs/{job_id}/events",
        f"/api/v1/orgs/{org_b}/jobs/{job_id}/usage",
        f"/api/v1/orgs/{org_b}/audit-events",
        f"/api/v1/orgs/{org_b}/usage-events",
    ]


def test_a_cannot_read_through_bs_organization_path(alice, ids, bobs_job):
    for path in _b_paths(ids, bobs_job):
        response = alice.get(path)
        assert response.status_code == 404, path
        assert response.json()["error"]["code"] == "organization_not_found", path


def test_a_cannot_read_bs_ids_through_own_organization_path(alice, ids, bobs_job):
    """Own org in the path (membership passes), tenant B's IDs after it."""
    org_a = ids["org_a"]
    for path in (
        f"/api/v1/orgs/{org_a}/brands/{ids['brand_b']}",
        f"/api/v1/orgs/{org_a}/jobs/{bobs_job}",
        f"/api/v1/orgs/{org_a}/jobs/{bobs_job}/result",
        f"/api/v1/orgs/{org_a}/jobs/{bobs_job}/events",
        f"/api/v1/orgs/{org_a}/jobs/{bobs_job}/usage",
    ):
        assert alice.get(path).status_code == 404, path


def test_a_lists_never_contain_bs_rows(alice, ids, bobs_job):
    org_a = ids["org_a"]
    brands = alice.get(f"/api/v1/orgs/{org_a}/brands").json()["items"]
    assert {b["organization_id"] for b in brands} == {str(org_a)}
    assert alice.get(f"/api/v1/orgs/{org_a}/jobs").json()["items"] == []
    assert alice.get(f"/api/v1/orgs/{org_a}/jobs?brand_id={ids['brand_b']}").json()["items"] == []
    assert alice.get(f"/api/v1/orgs/{org_a}/usage-events").json()["items"] == []
    audit = alice.get(f"/api/v1/orgs/{org_a}/audit-events").json()["items"]
    assert all(e["job_id"] != bobs_job for e in audit)


def test_a_cannot_modify_bs_brand(alice, ids, owner_engine):
    for org in (ids["org_a"], ids["org_b"]):
        response = alice.patch(
            f"/api/v1/orgs/{org}/brands/{ids['brand_b']}", json={"version": 1, "name": "Hijacked"}
        )
        assert response.status_code == 404
    assert scalar(owner_engine, "SELECT name FROM brands WHERE id = :i", i=ids["brand_b"]) == "Fjord Outdoor"
    assert scalar(owner_engine, "SELECT version FROM brands WHERE id = :i", i=ids["brand_b"]) == 1


def test_a_cannot_create_in_bs_organization(alice, ids, owner_engine):
    response = alice.post(
        f"/api/v1/orgs/{ids['org_b']}/brands", json={"name": "Planted", "slug": "planted"}
    )
    assert response.status_code == 404
    assert scalar(owner_engine, "SELECT count(*) FROM brands WHERE slug = 'planted'") == 0


def test_a_cannot_submit_a_job_for_bs_brand(alice, ids, owner_engine):
    for org in (ids["org_a"], ids["org_b"]):
        assert submit(alice, org, ids["brand_b"]).status_code == 404
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 0


def test_a_cannot_cancel_bs_job(alice, bob, ids, owner_engine):
    job_id = submit(bob, ids["org_b"], ids["brand_b"]).json()["id"]
    for org in (ids["org_a"], ids["org_b"]):
        assert alice.post(f"/api/v1/orgs/{org}/jobs/{job_id}/cancel").status_code == 404
    assert job_row(owner_engine, job_id)["status"] == "queued"


def test_tenant_cannot_be_chosen_in_body_or_headers(alice, ids, owner_engine):
    org_a, org_b = ids["org_a"], ids["org_b"]
    smuggled = alice.post(
        f"/api/v1/orgs/{org_a}/brands",
        json={"name": "Smuggled", "slug": "smuggled", "organization_id": str(org_b)},
    )
    assert smuggled.status_code == 422  # unknown fields are rejected outright

    created = alice.post(
        f"/api/v1/orgs/{org_a}/brands",
        json={"name": "Header Trick", "slug": "header-trick"},
        headers={"X-Organization-Id": str(org_b), "X-Tenant-Id": str(org_b)},
    )
    assert created.status_code == 201
    assert created.json()["organization_id"] == str(org_a)
    assert scalar(owner_engine, "SELECT count(*) FROM brands WHERE organization_id = :o", o=org_b) == 1

    job = alice.post(
        f"/api/v1/orgs/{org_a}/jobs",
        json={"kind": "brand_snapshot", "brand_id": str(ids["brand_a"]), "organization_id": str(org_b)},
        headers={"Idempotency-Key": uuid.uuid4().hex},
    )
    assert job.status_code == 422


def test_idempotency_keys_are_scoped_per_tenant(alice, bob, ids):
    key = "shared-key-" + uuid.uuid4().hex
    a = submit(alice, ids["org_a"], ids["brand_a"], key)
    b = submit(bob, ids["org_b"], ids["brand_b"], key)
    assert a.status_code == b.status_code == 201
    assert a.json()["id"] != b.json()["id"]
    assert b.json()["organization_id"] == str(ids["org_b"])


def test_roles_are_enforced_server_side(client_for, ids, owner_engine):
    viewer = client_for("viewer@aurora.test")
    org_a = ids["org_a"]
    assert viewer.get(f"/api/v1/orgs/{org_a}/brands").status_code == 200
    denied = [
        viewer.post(f"/api/v1/orgs/{org_a}/brands", json={"name": "V", "slug": "v-brand"}),
        viewer.patch(f"/api/v1/orgs/{org_a}/brands/{ids['brand_a']}", json={"version": 1, "name": "V"}),
        submit(viewer, org_a, ids["brand_a"]),
        viewer.get(f"/api/v1/orgs/{org_a}/audit-events"),
        viewer.get(f"/api/v1/orgs/{org_a}/usage-events"),
    ]
    for response in denied:
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"
    assert scalar(owner_engine, "SELECT count(*) FROM jobs") == 0

    editor = client_for("editor@aurora.test")
    job = submit(editor, org_a, ids["brand_a"])
    assert job.status_code == 201
    assert viewer.post(f"/api/v1/orgs/{org_a}/jobs/{job.json()['id']}/cancel").status_code == 403
    assert editor.get(f"/api/v1/orgs/{org_a}/usage-events").status_code == 403


def test_removed_member_loses_access_immediately(alice, ids, owner_engine):
    assert alice.get(f"/api/v1/orgs/{ids['org_a']}/brands").status_code == 200
    with owner_engine.begin() as conn:
        conn.execute(text("DELETE FROM memberships WHERE user_id = :u"),
                     {"u": ids["users"]["owner@aurora.test"]})
    assert alice.get(f"/api/v1/orgs/{ids['org_a']}/brands").status_code == 404
