"""Shared fixtures. Tests run against a real PostgreSQL (``glowlabs_test``),
dropped, re-provisioned and migrated from empty at the start of every run, and
use the same restricted database roles as production code."""

from __future__ import annotations

import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text

from glowlabs.api.app import create_app
from glowlabs.config import Settings
from glowlabs.db.engine import make_engine
from glowlabs.db.migrate import upgrade
from glowlabs.db.provision import provision
from glowlabs.seed import seed

TEST_DB = "glowlabs_test"
# Synthetic password for synthetic fixture users in a throwaway database.
TEST_PASSWORD = "test-only-password-not-a-secret"
HANDLERS = Path(__file__).parent / "handlers"

TABLES = (
    "usage_events, audit_events, job_results, jobs, brands, memberships,"
    " sessions, organizations, users"
)


@pytest.fixture(scope="session")
def settings(tmp_path_factory) -> Settings:
    return Settings(
        db_name=TEST_DB,
        # Throwaway storage root: tests never touch the application's files.
        storage_root=str(tmp_path_factory.mktemp("storage")),
        upload_max_bytes=64 * 1024,
        job_retry_base_seconds=0.05,
        job_attempt_timeout_seconds=30,
        worker_poll_seconds=0.05,
        snapshot_step_delay_ms=0,
    )


@pytest.fixture(scope="session")
def database(settings: Settings) -> str:
    provision(settings, TEST_DB, drop=True)
    upgrade(settings, TEST_DB)
    return TEST_DB


@pytest.fixture(scope="session")
def owner_engine(settings: Settings, database: str) -> Iterator[Engine]:
    """Schema owner: fixture setup and assertions only, never the code under test."""
    engine = create_engine(settings.db_url("migrator", database))
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def app_engine(settings: Settings, database: str) -> Iterator[Engine]:
    engine = make_engine(settings, "app", database)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def worker_engine(settings: Settings, database: str) -> Iterator[Engine]:
    engine = make_engine(settings, "worker", database)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def ids(owner_engine: Engine) -> dict[str, Any]:
    """Fresh two-tenant fixtures for every test."""
    with owner_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLES} CASCADE"))
        data = seed(conn, TEST_PASSWORD)
    data["org_a"] = data["orgs"]["aurora-studio"]
    data["org_b"] = data["orgs"]["boreal-media"]
    data["brand_a"] = data["brands"]["cafe-lumen"]
    data["brand_b"] = data["brands"]["fjord-outdoor"]
    return data


class ApiClient:
    """TestClient with the session cookie and CSRF header of one user."""

    def __init__(self, app, email: str | None = None) -> None:
        self.http = TestClient(app)
        self.me: dict[str, Any] = {}
        if email:
            self.login(email)

    def login(self, email: str, password: str = TEST_PASSWORD):
        response = self.http.post("/api/v1/auth/login", json={"email": email, "password": password})
        if response.status_code == 200:
            self.me = response.json()
            self.http.headers["X-CSRF-Token"] = self.me["csrf_token"]
        return response

    def __getattr__(self, name: str):
        return getattr(self.http, name)


@pytest.fixture
def app(settings: Settings, app_engine: Engine):
    return create_app(settings, app_engine)


@pytest.fixture
def provider_settings(settings: Settings) -> Settings:
    """Settings with the deterministic fake provider switched on (F2-01)."""
    return settings.model_copy(update={"ai_provider": "fake"})


@pytest.fixture
def provider_app(provider_settings: Settings, app_engine: Engine):
    return create_app(provider_settings, app_engine)


@pytest.fixture
def palice(provider_app) -> "ApiClient":
    """Owner of organization A on an app with the fake provider configured."""
    return ApiClient(provider_app, "owner@aurora.test")


@pytest.fixture
def pbob(provider_app) -> "ApiClient":
    return ApiClient(provider_app, "owner@boreal.test")


@pytest.fixture
def meta_settings(settings: Settings) -> Settings:
    """Settings with the built-in Meta mock on and a fresh token key."""
    from glowlabs.integrations.meta import crypto

    return settings.model_copy(update={"meta_mode": "mock", "meta_token_key": crypto.new_key()})


@pytest.fixture
def meta_app(meta_settings: Settings, app_engine: Engine):
    return create_app(meta_settings, app_engine)


@pytest.fixture
def malice(meta_app) -> "ApiClient":
    """Owner of organization A on an app with the Meta mock configured."""
    return ApiClient(meta_app, "owner@aurora.test")


@pytest.fixture
def mbob(meta_app) -> "ApiClient":
    return ApiClient(meta_app, "owner@boreal.test")


@pytest.fixture
def client_for(app) -> Callable[[str], ApiClient]:
    return lambda email: ApiClient(app, email)


@pytest.fixture
def alice(client_for) -> ApiClient:
    """Owner of organization A (Aurora Studio)."""
    return client_for("owner@aurora.test")


@pytest.fixture
def bob(client_for) -> ApiClient:
    """Owner of organization B (Boreal Media)."""
    return client_for("owner@boreal.test")


def handler_command(script: str, *args: Any) -> list[str]:
    return [sys.executable, "-X", "utf8", str(HANDLERS / script), *[str(a) for a in args]]


def wait_for(predicate: Callable[[], Any], timeout: float = 15.0, interval: float = 0.05) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise AssertionError("condition not met within timeout")


def job_row(owner_engine: Engine, job_id) -> dict[str, Any]:
    with owner_engine.connect() as conn:
        return dict(
            conn.execute(text("SELECT * FROM jobs WHERE id = :id"), {"id": job_id}).mappings().one()
        )


def scalar(owner_engine: Engine, sql: str, **params: Any) -> Any:
    with owner_engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def submit(client: ApiClient, org_id, brand_id, key: str | None = None):
    import uuid

    return client.post(
        f"/api/v1/orgs/{org_id}/jobs",
        json={"kind": "brand_snapshot", "brand_id": str(brand_id)},
        headers={"Idempotency-Key": key or uuid.uuid4().hex},
    )


def submit_summary(client: ApiClient, org_id, brand_id, job_input: dict | None, key: str | None = None):
    """Submit a ``structured_summary`` job; ``job_input=None`` omits the field."""
    import uuid

    body: dict[str, Any] = {"kind": "structured_summary", "brand_id": str(brand_id)}
    if job_input is not None:
        body["input"] = job_input
    return client.post(
        f"/api/v1/orgs/{org_id}/jobs", json=body, headers={"Idempotency-Key": key or uuid.uuid4().hex}
    )
