"""Run one metered operation under a budget reservation.

    reserve -> mark dispatched -> call the provider -> settle | release | unresolved

Each step is its own committed transaction, so a crash at any point leaves a
state that says what may have happened (docs/budgets.md). The provider is
reached through ``MeteredAdapter`` and only ever sees the reservation's
``provider_operation_id``: an identity assigned by the database, unique across
tenants and the same for every retry and lookup of that reservation. The
caller's ``operation_key`` is scoped to one organization and is never sent.
No real adapter exists yet. The test suite
drives this with a deterministic fake and calls no external service.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import Connection

from glowlabs.budgets import service
from glowlabs.budgets.fingerprint import DEFAULT_OPERATION_TYPE
from glowlabs.budgets.service import Actor


@dataclass(frozen=True)
class Charged:
    """The provider performed the operation and reported what it charged."""

    actual_amount: Decimal
    payload: Any = None


@dataclass(frozen=True)
class NotCharged:
    """The provider definitely did not charge (refused before doing any work)."""

    reason: str


@dataclass(frozen=True)
class Unknown:
    """The provider cannot say whether this operation was charged."""

    reason: str


ProviderAnswer = Charged | NotCharged | Unknown


class MeteredAdapter(Protocol):
    def execute(self, provider_operation_id: str, request: Any) -> Charged | NotCharged:
        """Perform the operation. The provider must treat
        ``provider_operation_id`` as its idempotency key. Any exception means
        the outcome is unknown."""

    def lookup(self, provider_operation_id: str) -> ProviderAnswer:
        """What the provider knows about an operation sent earlier under the
        same ``provider_operation_id``."""


class OperationUnresolved(Exception):
    """The reservation needs reconciliation; the operation was not (re)sent."""

    def __init__(self, reservation: dict[str, Any]) -> None:
        super().__init__(reservation["resolution_reason"])
        self.reservation = reservation


class OperationNotCharged(Exception):
    """The operation did not run and nothing was charged."""

    def __init__(self, reservation: dict[str, Any]) -> None:
        super().__init__(reservation["resolution_reason"])
        self.reservation = reservation


@dataclass(frozen=True)
class Outcome:
    reservation: dict[str, Any]
    payload: Any
    replayed: bool


def run_metered(
    tx: Callable[[], AbstractContextManager[Connection]],
    adapter: MeteredAdapter,
    *,
    org_id: UUID,
    category: str,
    provider: str | None,
    estimate: Decimal,
    currency: str,
    operation_key: str,
    actor: Actor,
    on: date,
    request: Any = None,
    job_id: UUID | None = None,
    description: str | None = None,
    operation_type: str = DEFAULT_OPERATION_TYPE,
    operation_version: int = 1,
) -> Outcome:
    """``tx`` opens a tenant-scoped transaction (commit on exit). Raises
    ``service.BudgetExceeded`` / ``service.NoBudget`` before anything is sent,
    and ``service.OperationKeyConflict`` if ``operation_key`` was used for a
    different request, operation type or version: nothing is sent, looked up
    or replayed then. ``request`` follows ``glowlabs.budgets.fingerprint``."""
    with tx() as conn:
        reservation, _ = service.reserve(
            conn, org_id=org_id, category=category, provider=provider, amount=estimate,
            currency=currency, operation_key=operation_key, actor=actor, on=on, job_id=job_id,
            description=description, request=request, operation_type=operation_type,
            operation_version=operation_version,
        )
    res_id = reservation["id"]
    provider_operation_id = reservation["provider_operation_id"]

    # Repeated call for an operation that already has an outcome.
    if reservation["status"] == "settled":
        return Outcome(reservation, None, replayed=True)
    if reservation["status"] == "released":
        raise OperationNotCharged(reservation)
    if reservation["status"] == "reconciliation_required":
        raise OperationUnresolved(reservation)

    if reservation["dispatched_at"] is not None:
        # An earlier attempt may have reached the provider. Ask; never resend blindly.
        try:
            answer: ProviderAnswer = adapter.lookup(provider_operation_id)
        except Exception:  # noqa: BLE001 - any failure means "cannot tell"
            answer = Unknown("lookup_failed")
        return _apply(tx, res_id, answer, actor, replayed=True, after_lookup=True)

    with tx() as conn:
        service.mark_dispatched(conn, res_id, actor)
    try:
        answer = adapter.execute(provider_operation_id, request)
    except Exception:  # noqa: BLE001 - timeout, dropped connection, crash in the client
        answer = Unknown("outcome_unknown_after_dispatch")
    return _apply(tx, res_id, answer, actor, replayed=False, after_lookup=False)


def _apply(
    tx: Callable[[], AbstractContextManager[Connection]],
    reservation_id: UUID,
    answer: ProviderAnswer,
    actor: Actor,
    *,
    replayed: bool,
    after_lookup: bool,
) -> Outcome:
    with tx() as conn:
        if isinstance(answer, Charged):
            updated = service.settle(conn, reservation_id, answer.actual_amount, actor)
        elif isinstance(answer, NotCharged):
            updated = service.release(conn, reservation_id, answer.reason, actor, confirmed_no_charge=True)
        else:
            reason = "provider_cannot_confirm_earlier_attempt" if after_lookup else answer.reason
            updated = service.mark_uncertain(conn, reservation_id, reason, actor)
    if isinstance(answer, Charged):
        return Outcome(updated, answer.payload, replayed)
    if isinstance(answer, NotCharged):
        raise OperationNotCharged(updated)
    raise OperationUnresolved(updated)
