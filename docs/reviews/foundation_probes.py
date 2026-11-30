"""Codex review probes; run explicitly, isolated from application data."""
import sys
from pathlib import Path
from decimal import Decimal

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests/backend"))
import conftest
conftest.TEST_DB = "glowlabs_review_20261130"
pytest_plugins = ["conftest"]

from budget_helpers import ACTOR, TODAY, make_budget
from glowlabs.budgets.metered import Charged, run_metered
from glowlabs.budgets.service import OperationKeyConflict
from glowlabs.db.engine import tenant_tx


class IdempotentProvider:
    def __init__(self):
        self.results = {}

    def execute(self, key, request):
        return self.results.setdefault(key, Charged(Decimal("1"), request))

    def lookup(self, key):
        return self.results[key]


def run(engine, org, provider, request):
    return run_metered(
        lambda: tenant_tx(engine, org_id=org), provider,
        org_id=org, category="research", provider="test-provider",
        estimate=Decimal("1"), currency="USD", operation_key="research-1",
        actor=ACTOR, on=TODAY, request=request,
    )


def test_provider_identity_is_tenant_scoped(owner_engine, app_engine, ids):
    for org in (ids["org_a"], ids["org_b"]):
        make_budget(owner_engine, org)
    provider = IdempotentProvider()
    run(app_engine, ids["org_a"], provider, {"private": "tenant-a"})
    second = run(app_engine, ids["org_b"], provider, {"private": "tenant-b"})
    assert second.payload == {"private": "tenant-b"}


def test_changed_request_conflicts(owner_engine, app_engine, ids):
    make_budget(owner_engine, ids["org_a"])
    provider = IdempotentProvider()
    run(app_engine, ids["org_a"], provider, {"query": "original"})
    with pytest.raises(OperationKeyConflict):
        run(app_engine, ids["org_a"], provider, {"query": "different"})
