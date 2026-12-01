"""A downgrade must not strand an open reservation (disposable DB only).

Adapted on 2026-11-30 (session 2026-11-30-03) as the review asked for the
"safe refusal" correction of FND-R2b. The original probe, which expected the
downgrade to succeed and the release to work afterwards, is commit 2fc849b in
Git history. This version asserts
instead that the downgrade is refused atomically and that the reservation
still completes its normal lifecycle at revision 0008.

Changed again on 2026-12-01 (session 2026-12-01-02), two lines only: the probe
compared the revision with the literal "0008", which was the schema head when
it was written. Later migrations (0009, 0010) moved the head, so it now
compares with the revision it read before the attempt. The refusal, atomicity
and lifecycle assertions are as accepted at b2cd3dc.
"""
import sys
from pathlib import Path

import psycopg
import pytest
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent))
import foundation_probes
import conftest
from alembic import command
from budget_helpers import ACTOR, call, make_budget, reserve
from glowlabs.budgets import service
from glowlabs.db.migrate import alembic_config, upgrade

pytest_plugins = ["conftest"]


def _schema_and_data(owner_engine):
    with owner_engine.connect() as conn:
        rows = lambda sql: [tuple(r) for r in conn.execute(text(sql))]  # noqa: E731
        return (
            rows("SELECT version_num FROM alembic_version"),
            rows("SELECT conname, convalidated, pg_get_constraintdef(oid) FROM pg_constraint"
                 " WHERE conrelid = 'budget_reservations'::regclass ORDER BY conname"),
            rows("SELECT t::text FROM budget_reservations t ORDER BY id"),
            rows("SELECT t::text FROM budget_ledger t ORDER BY id"),
        )


def test_downgrade_is_refused_and_open_v2_reservation_can_still_close(
    settings, owner_engine, app_engine, ids,
):
    make_budget(owner_engine, ids["org_a"])
    row, _ = reserve(app_engine, ids["org_a"], "downgrade-review-1")
    assert row["request_fingerprint"].startswith("v2:")
    before = _schema_and_data(owner_engine)
    head = before[0]
    assert len(head) == 1 and head[0][0] >= "0008"
    try:
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState) as refusal:
            command.downgrade(alembic_config(settings, conftest.TEST_DB), "0007")
        assert "downgrade to 0007 refused: 1 budget reservation(s)" in str(refusal.value)
        # Atomic: revision, constraints, rows, identities and ledger unchanged.
        assert _schema_and_data(owner_engine) == before
        closed = call(app_engine, ids["org_a"], service.release,
                      row["id"], "not_dispatched", ACTOR)
        assert closed["status"] == "released"
        assert closed["provider_operation_id"] == row["provider_operation_id"]
        assert closed["request_fingerprint"] == row["request_fingerprint"]
        # A closed v2 reservation still blocks the downgrade.
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            command.downgrade(alembic_config(settings, conftest.TEST_DB), "0007")
        assert _schema_and_data(owner_engine)[0] == head
    finally:
        upgrade(settings, conftest.TEST_DB, "head")
