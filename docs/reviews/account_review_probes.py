"""Account review probes on a disposable database; no real user changes."""
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests/backend"))
import conftest
conftest.TEST_DB = "glowlabs_review_accounts_20261201"
pytest_plugins = ["conftest"]

from conftest import ApiClient, TEST_PASSWORD
from account_helpers import NEW_PASSWORD, add_user, invite, invitations_url
from glowlabs.api import routes_auth


def test_old_password_login_cannot_survive_password_change(app, alice, monkeypatch):
    verified = threading.Event()
    resume = threading.Event()
    original = routes_auth.verify_password
    result = {}
    stale_client = ApiClient(app)

    def paused_verify(stored, supplied):
        valid = original(stored, supplied)
        if supplied == TEST_PASSWORD and not verified.is_set():
            verified.set()
            assert resume.wait(15), "test synchronization timed out"
        return valid

    monkeypatch.setattr(routes_auth, "verify_password", paused_verify)

    def login():
        try:
            result["response"] = stale_client.login("owner@aurora.test", TEST_PASSWORD)
        except Exception as error:
            result["error"] = error

    thread = threading.Thread(target=login)
    thread.start()
    try:
        assert verified.wait(10)
        changed = alice.post("/api/v1/auth/password", json={
            "current_password": TEST_PASSWORD, "new_password": NEW_PASSWORD,
        })
        assert changed.status_code == 200
    finally:
        resume.set()
        thread.join(15)
    assert not thread.is_alive()
    assert "error" not in result, result
    response = result["response"]
    assert response.status_code != 200 or stale_client.get("/api/v1/auth/me").status_code == 401, (
        "Old-password login issued a valid session after password change committed"
    )


def test_admin_cannot_replace_owner_invitation(app, alice, ids, owner_engine):
    add_user(owner_engine, "admin.review@aurora.test", ids["org_a"], "admin")
    admin = ApiClient(app, "admin.review@aurora.test")
    created = invite(alice, ids["org_a"], "future.owner@aurora.test", "owner")
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    # Direct revocation correctly denies this administrator.
    denied = admin.post(f"{invitations_url(ids['org_a'])}/{invitation_id}/revoke")
    assert denied.status_code == 403
    # Replacement must not provide a second route to the same forbidden effect.
    replaced = invite(admin, ids["org_a"], "future.owner@aurora.test", "viewer")
    assert replaced.status_code == 403, (
        f"Administrator replaced owner's invitation: HTTP {replaced.status_code}"
    )
