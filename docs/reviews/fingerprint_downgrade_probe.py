"""A downgrade must not strand an open reservation (disposable DB only)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import foundation_probes
import conftest
from alembic import command
from budget_helpers import ACTOR, call, make_budget, reserve
from glowlabs.budgets import service
from glowlabs.db.migrate import alembic_config, upgrade

pytest_plugins = ["conftest"]


def test_open_v2_reservation_can_close_after_downgrade(
    settings, owner_engine, app_engine, ids,
):
    make_budget(owner_engine, ids["org_a"])
    row, _ = reserve(app_engine, ids["org_a"], "downgrade-review-1")
    assert row["request_fingerprint"].startswith("v2:")
    command.downgrade(alembic_config(settings, conftest.TEST_DB), "0007")
    try:
        closed = call(app_engine, ids["org_a"], service.release,
                      row["id"], "not_dispatched", ACTOR)
        assert closed["status"] == "released"
    finally:
        upgrade(settings, conftest.TEST_DB, "head")
