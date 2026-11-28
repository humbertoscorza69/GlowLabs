"""Read-your-writes over real HTTP.

Regression test: the request transaction must be committed BEFORE the response
is sent. Otherwise a fast client can log in (200) and have its very next
request rejected (401), or create a job and not find it. The in-process
TestClient cannot show this, so these tests run a real uvicorn server on an
ephemeral loopback port.
"""

import socket
import threading
import time
import uuid

import httpx
import pytest
import uvicorn

from conftest import TEST_PASSWORD
from glowlabs.api.app import create_app


@pytest.fixture
def base_url(settings, app_engine):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings, app_engine), host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "server did not start"
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def test_requests_right_after_a_write_see_it(base_url, ids):
    org, brand = ids["org_a"], ids["brand_a"]
    for _ in range(40):
        with httpx.Client(base_url=base_url) as client:
            login = client.post(
                "/api/v1/auth/login", json={"email": "owner@aurora.test", "password": TEST_PASSWORD}
            )
            assert login.status_code == 200
            # Immediately use the session that the login just created.
            assert client.get(f"/api/v1/orgs/{org}/brands").status_code == 200

            created = client.post(
                f"/api/v1/orgs/{org}/jobs",
                json={"kind": "brand_snapshot", "brand_id": str(brand)},
                headers={"Idempotency-Key": uuid.uuid4().hex,
                         "X-CSRF-Token": login.json()["csrf_token"]},
            )
            assert created.status_code == 201
            # Immediately read the job that was just created.
            assert client.get(f"/api/v1/orgs/{org}/jobs/{created.json()['id']}").status_code == 200
