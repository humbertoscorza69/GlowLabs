"""Helpers for budget tests: a budget fixture builder, service shortcuts and a
deterministic fake provider. Nothing here calls an external service."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from glowlabs.budgets import service
from glowlabs.budgets.metered import Charged, NotCharged, ProviderAnswer, Unknown
from glowlabs.budgets.service import Actor
from glowlabs.db.engine import tenant_tx

TODAY = date.today()
ACTOR = Actor(label="test:operation")


def make_budget(owner_engine, org_id, *, limit="10", category="research", provider=None,
                currency="USD", month: date = TODAY, status="active"):
    with owner_engine.begin() as conn:
        return conn.execute(
            text("INSERT INTO budgets (organization_id, category, provider, period_month, currency,"
                 " limit_amount, status) VALUES (:o, :c, :p, date_trunc('month', CAST(:m AS date))::date,"
                 " :cur, :l, :s) RETURNING id"),
            {"o": org_id, "c": category, "p": provider, "m": month, "cur": currency,
             "l": Decimal(limit), "s": status},
        ).scalar_one()


def reserve(engine, org_id, key, amount="1", *, category="research", provider=None,
            currency="USD", job_id=None, ttl_seconds=3600):
    with tenant_tx(engine, org_id=org_id) as conn:
        return service.reserve(
            conn, org_id=org_id, category=category, provider=provider, amount=Decimal(amount),
            currency=currency, operation_key=key, actor=ACTOR, on=TODAY, job_id=job_id,
            ttl_seconds=ttl_seconds,
        )


def call(engine, org_id, function, *args, **kwargs):
    """Run one service transition in its own tenant transaction."""
    with tenant_tx(engine, org_id=org_id) as conn:
        return function(conn, *args, **kwargs)


def summary(owner_engine, budget_id) -> dict[str, Any]:
    with owner_engine.connect() as conn:
        return service.summary(conn, budget_id)


def reservation(owner_engine, reservation_id) -> dict[str, Any]:
    with owner_engine.connect() as conn:
        return dict(conn.execute(
            text("SELECT * FROM budget_reservations WHERE id = :i"), {"i": reservation_id}
        ).mappings().one())


def ledger(owner_engine, reservation_id) -> list[tuple]:
    with owner_engine.connect() as conn:
        return [tuple(r) for r in conn.execute(
            text("SELECT entry_type, amount_kind, amount, reason FROM budget_ledger"
                 " WHERE reservation_id = :i ORDER BY created_at, id"), {"i": reservation_id})]


class FakeProvider:
    """Deterministic metered provider. ``script`` maps an operation key to what
    ``execute`` does: a ``Charged``/``NotCharged`` answer, or an exception to
    raise (optionally after the charge was made, like a lost response)."""

    def __init__(self) -> None:
        self.script: dict[str, Any] = {}
        self.charges: dict[str, Decimal] = {}
        self.executed: list[str] = []
        self.lookups: list[str] = []
        self.can_look_up = True

    def execute(self, operation_key: str, request: Any) -> Charged | NotCharged:
        self.executed.append(operation_key)
        if operation_key in self.charges:  # idempotent on the provider side
            return Charged(self.charges[operation_key])
        step = self.script.get(operation_key, Charged(Decimal("1")))
        if isinstance(step, tuple):  # ("charge_then_fail", amount)
            self.charges[operation_key] = Decimal(step[1])
            raise TimeoutError("response lost after the provider charged")
        if isinstance(step, Exception):
            raise step
        if isinstance(step, Charged):
            self.charges[operation_key] = step.actual_amount
        return step

    def lookup(self, operation_key: str) -> ProviderAnswer:
        self.lookups.append(operation_key)
        if not self.can_look_up:
            return Unknown("provider_has_no_lookup")
        if operation_key in self.charges:
            return Charged(self.charges[operation_key])
        return NotCharged("provider_has_no_record")
