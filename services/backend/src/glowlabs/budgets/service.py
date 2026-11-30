"""Budget reservations. Semantics: docs/budgets.md.

Every function takes a connection whose transaction already carries the tenant
context (``glowlabs.db.engine``); row level security scopes every statement.
Callers commit. Transitions are idempotent: repeating one writes nothing.

Capacity is checked under a per-budget advisory lock taken inside the
transaction, so concurrent reservations against one budget are serialized and
each sees the reservations committed before it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from glowlabs.budgets.fingerprint import (
    DEFAULT_OPERATION_TYPE, fingerprint_as_stored, request_fingerprint,
)
from glowlabs.domain.snapshot import sha256_hex
from glowlabs.jobs.queue import audit

CATEGORIES = ("ai_inference", "research", "media_processing", "other")
DEFAULT_TTL_SECONDS = 24 * 3600
_SIX_PLACES = Decimal("0.000001")
# Amounts are rounded the same way whatever decimal context the caller has.
_MONEY_CONTEXT = Context(prec=60, rounding=ROUND_HALF_EVEN)


class BudgetError(Exception):
    """Base class; ``code`` is a stable identifier for API errors."""

    code = "budget_error"


class NoBudget(BudgetError):
    code = "no_applicable_budget"


class BudgetExceeded(BudgetError):
    code = "budget_exceeded"

    def __init__(self, available: Decimal, requested: Decimal) -> None:
        super().__init__(f"requested {requested}, available {available}")
        self.available = available
        self.requested = requested


class CurrencyMismatch(BudgetError):
    code = "budget_currency_mismatch"


class OperationKeyConflict(BudgetError):
    code = "operation_key_reused"


class LegacyReservation(OperationKeyConflict):
    """The key belongs to a reservation made before requests were bound to
    their key (migration 0007). Its request cannot be verified, so it is never
    executed, looked up or replayed; it is closed by the job-end trigger, the
    expiry sweep or manual reconciliation."""

    code = "operation_key_predates_request_binding"


class UnverifiableFingerprint(OperationKeyConflict):
    """The key belongs to a reservation whose fingerprint was written by an
    earlier version of the canonical form that cannot verify this request
    (``v1`` and a request holding a ``Decimal``; review finding FND-R2a). It
    is treated like a legacy reservation: never executed, looked up or
    replayed through this key."""

    code = "operation_key_fingerprint_unverifiable"


class ReservationNotFound(BudgetError):
    code = "reservation_not_found"


class InvalidTransition(BudgetError):
    code = "reservation_closed"


class SettlementConflict(BudgetError):
    code = "reservation_settled_with_other_amount"


class ChargeMayBeUnresolved(BudgetError):
    """A dispatched operation cannot be released without confirmation."""

    code = "charge_may_be_unresolved"


@dataclass(frozen=True)
class Actor:
    label: str
    user_id: UUID | None = None


def money(value: Decimal | int | str) -> Decimal:
    return Decimal(value).quantize(_SIX_PLACES, context=_MONEY_CONTEXT)


def _lock_budget(conn: Connection, budget_id: UUID) -> None:
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended('glowlabs.budget:' || :id, 0))"),
        {"id": str(budget_id)},
    )


_SUMMARY_SQL = """
SELECT (b.limit_amount
        - coalesce(sum(r.actual_amount) FILTER (WHERE r.status = 'settled'), 0)
        - coalesce(sum(r.amount_reserved) FILTER (WHERE r.status = 'reserved'), 0)
        - coalesce(sum(r.amount_reserved) FILTER (WHERE r.status = 'reconciliation_required'), 0)
       )::numeric(20, 6) AS available,
       coalesce(sum(r.actual_amount) FILTER (WHERE r.status = 'settled'), 0)::numeric(20, 6)
         AS actual_settled,
       coalesce(sum(r.amount_reserved) FILTER (WHERE r.status = 'reserved'), 0)::numeric(20, 6)
         AS reserved_estimate,
       coalesce(sum(r.amount_reserved) FILTER (WHERE r.status = 'reconciliation_required'), 0
       )::numeric(20, 6) AS unresolved_estimate,
       coalesce(sum(r.amount_reserved) FILTER (WHERE r.status = 'released'), 0)::numeric(20, 6)
         AS released_estimate,
       count(r.id) FILTER (WHERE r.status = 'reserved') AS reserved_count,
       count(r.id) FILTER (WHERE r.status = 'reconciliation_required') AS unresolved_count,
       count(r.id) FILTER (WHERE r.status = 'settled') AS settled_count,
       count(r.id) FILTER (WHERE r.status = 'released') AS released_count
  FROM budgets b LEFT JOIN budget_reservations r ON r.budget_id = b.id
 WHERE b.id = :id GROUP BY b.id
"""


def summary(conn: Connection, budget_id: UUID) -> dict[str, Any]:
    """Amounts of one budget. Estimates and actual charges stay in separate
    fields; ``available`` is the capacity left, not a total of charges."""
    row = conn.execute(text(_SUMMARY_SQL), {"id": budget_id}).mappings().first()
    if row is None:
        raise NoBudget()
    return dict(row)


def find_budget(
    conn: Connection, *, category: str, provider: str | None, on: date
) -> dict[str, Any] | None:
    """Active budget for the month of ``on``: the provider's own if it exists,
    otherwise the category-wide one."""
    row = conn.execute(
        text(
            "SELECT * FROM budgets WHERE category = :category AND status = 'active'"
            " AND period_month = date_trunc('month', CAST(:on AS date))::date"
            " AND (provider = :provider OR provider IS NULL)"
            " ORDER BY provider NULLS LAST LIMIT 1"
        ),
        {"category": category, "provider": provider, "on": on},
    ).mappings().first()
    return dict(row) if row is not None else None


def _ledger(
    conn: Connection,
    reservation: dict[str, Any],
    entry_type: str,
    actor: Actor,
    *,
    amount: Decimal | None = None,
    amount_kind: str | None = None,
    reason: str | None = None,
) -> bool:
    """Append one ledger entry. Returns False if this transition was already
    recorded, in which case nothing else is written either."""
    inserted = conn.execute(
        text(
            "INSERT INTO budget_ledger (organization_id, budget_id, reservation_id, entry_type,"
            " amount, amount_kind, currency, reason, actor_user_id, actor_label)"
            " VALUES (:org, :budget, :res, :type, :amount, :kind, :currency, :reason, :uid, :label)"
            " ON CONFLICT (reservation_id, entry_type) DO NOTHING RETURNING id"
        ),
        {
            "org": reservation["organization_id"],
            "budget": reservation["budget_id"],
            "res": reservation["id"],
            "type": entry_type,
            "amount": amount,
            "kind": amount_kind,
            "currency": reservation["currency"] if amount is not None else None,
            "reason": reason,
            "uid": actor.user_id,
            "label": actor.label,
        },
    ).scalar()
    if inserted is None:
        return False
    data: dict[str, Any] = {"budget_id": str(reservation["budget_id"])}
    if amount is not None:
        data[f"{amount_kind}_amount"] = str(amount)
        data["currency"] = reservation["currency"]
    if reason:
        data["reason"] = reason
    audit(
        conn,
        org_id=reservation["organization_id"],
        actor_user_id=actor.user_id,
        actor_label=actor.label,
        action=f"budget.reservation_{entry_type}",
        entity_type="budget_reservation",
        entity_id=reservation["id"],
        job_id=reservation["job_id"],
        data=data,
    )
    return True


def reserve(
    conn: Connection,
    *,
    org_id: UUID,
    category: str,
    provider: str | None,
    amount: Decimal,
    currency: str,
    operation_key: str,
    actor: Actor,
    on: date,
    job_id: UUID | None = None,
    description: str | None = None,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    request: Any = None,
    operation_type: str = DEFAULT_OPERATION_TYPE,
    operation_version: int = 1,
) -> tuple[dict[str, Any], bool]:
    """Hold ``amount`` (an estimate) against the applicable budget. Returns
    ``(reservation, created)``; the same ``operation_key`` with the same
    semantic request returns the existing reservation without reserving twice.
    The same key with any other request, operation type or version, or
    financial terms raises ``OperationKeyConflict``. ``request`` must follow
    the contract of ``glowlabs.budgets.fingerprint``; only its fingerprint is
    stored."""
    amount = money(amount)
    fields: dict[str, Any] = dict(
        org_id=org_id, operation_key=operation_key, operation_type=operation_type,
        operation_version=operation_version, category=category, provider=provider,
        amount=amount, currency=currency, job_id=job_id, request=request,
    )
    fingerprint = request_fingerprint(**fields)
    # Financial terms only; kept as written by migration 0005.
    request_hash = sha256_hex(
        {"category": category, "provider": provider, "amount": str(amount),
         "currency": currency, "job": str(job_id) if job_id else None}
    )

    def existing() -> dict[str, Any] | None:
        row = conn.execute(
            text("SELECT * FROM budget_reservations WHERE operation_key = :key"),
            {"key": operation_key},
        ).mappings().first()
        if row is None:
            return None
        if row["request_fingerprint"] is None:
            raise LegacyReservation()
        # Compared in the version the row was written with; never recomputed.
        expected = fingerprint_as_stored(row["request_fingerprint"], **fields)
        if expected is None:
            raise UnverifiableFingerprint()
        if row["request_fingerprint"] != expected or row["request_hash"] != request_hash:
            raise OperationKeyConflict()
        return dict(row)

    # A retry finds its reservation whatever has happened to the budget since.
    found = existing()
    if found is not None:
        return found, False

    budget = find_budget(conn, category=category, provider=provider, on=on)
    if budget is None:
        raise NoBudget()
    if budget["currency"] != currency:
        raise CurrencyMismatch()
    _lock_budget(conn, budget["id"])
    found = existing()  # a concurrent request with the same key may have won
    if found is not None:
        return found, False

    available = summary(conn, budget["id"])["available"]
    if amount > available:
        raise BudgetExceeded(available, amount)
    row = conn.execute(
        text(
            "INSERT INTO budget_reservations (organization_id, budget_id, job_id, operation_key,"
            " request_hash, request_fingerprint, description, amount_reserved, currency, expires_at,"
            " created_by, actor_label)"
            " VALUES (:org, :budget, :job, :key, :hash, :fingerprint, :description, :amount, :currency,"
            " clock_timestamp() + make_interval(secs => :ttl), :uid, :label) RETURNING *"
        ),
        {
            "org": org_id, "budget": budget["id"], "job": job_id, "key": operation_key,
            "hash": request_hash, "fingerprint": fingerprint, "description": description, "amount": amount,
            "currency": currency, "ttl": ttl_seconds, "uid": actor.user_id, "label": actor.label,
        },
    ).mappings().one()
    reservation = dict(row)
    _ledger(conn, reservation, "reserved", actor, amount=amount, amount_kind="estimate")
    return reservation, True


def _locked(conn: Connection, reservation_id: UUID) -> dict[str, Any]:
    row = conn.execute(
        text("SELECT * FROM budget_reservations WHERE id = :id FOR UPDATE"), {"id": reservation_id}
    ).mappings().first()
    if row is None:
        raise ReservationNotFound()
    return dict(row)


def _update(conn: Connection, reservation_id: UUID, set_clause: str, params: dict[str, Any]) -> dict:
    return dict(
        conn.execute(
            text(f"UPDATE budget_reservations SET {set_clause} WHERE id = :id RETURNING *"),
            {**params, "id": reservation_id},
        ).mappings().one()
    )


def mark_dispatched(conn: Connection, reservation_id: UUID, actor: Actor) -> dict[str, Any]:
    """Record that the request is about to leave for the provider. Commit this
    before sending: afterwards a charge may exist."""
    current = _locked(conn, reservation_id)
    if current["status"] != "reserved":
        raise InvalidTransition()
    if current["dispatched_at"] is not None:
        return current
    updated = _update(conn, reservation_id, "dispatched_at = clock_timestamp()", {})
    _ledger(conn, updated, "dispatched", actor)
    return updated


def settle(
    conn: Connection, reservation_id: UUID, actual_amount: Decimal, actor: Actor,
    *, note: str | None = None,
) -> dict[str, Any]:
    """Record the actual charge. Repeating it with the same amount is a no-op."""
    actual = money(actual_amount)
    current = _locked(conn, reservation_id)
    if current["status"] == "settled":
        if current["actual_amount"] != actual:
            raise SettlementConflict()
        return current
    if current["status"] == "released":
        raise InvalidTransition()
    updated = _update(
        conn, reservation_id,
        "status = 'settled', actual_amount = :actual, closed_at = clock_timestamp(),"
        " resolution_note = :note, resolved_by = :uid",
        {"actual": actual, "note": note, "uid": actor.user_id},
    )
    _ledger(conn, updated, "settled", actor, amount=actual, amount_kind="actual")
    return updated


def release(
    conn: Connection, reservation_id: UUID, reason: str, actor: Actor,
    *, confirmed_no_charge: bool = False, note: str | None = None,
) -> dict[str, Any]:
    """Free the held capacity because nothing was charged. A reservation that
    was dispatched, or is awaiting reconciliation, needs ``confirmed_no_charge``."""
    current = _locked(conn, reservation_id)
    if current["status"] == "released":
        return current
    if current["status"] == "settled":
        raise InvalidTransition()
    may_be_charged = current["dispatched_at"] is not None or current["status"] == "reconciliation_required"
    if may_be_charged and not confirmed_no_charge:
        raise ChargeMayBeUnresolved()
    updated = _update(
        conn, reservation_id,
        "status = 'released', resolution_reason = :reason, closed_at = clock_timestamp(),"
        " resolution_note = :note, resolved_by = :uid",
        {"reason": reason, "note": note, "uid": actor.user_id},
    )
    _ledger(conn, updated, "released", actor, reason=reason)
    return updated


def mark_uncertain(conn: Connection, reservation_id: UUID, reason: str, actor: Actor) -> dict[str, Any]:
    """The outcome is unknown and a charge may exist: keep holding the estimate
    until a person resolves it. Never turns an unknown charge into zero."""
    current = _locked(conn, reservation_id)
    if current["status"] != "reserved":
        return current  # already unresolved, or already final
    updated = _update(
        conn, reservation_id,
        "status = 'reconciliation_required', resolution_reason = :reason", {"reason": reason},
    )
    _ledger(conn, updated, "reconciliation_required", actor, reason=reason)
    return updated


def expire_stale(conn: Connection) -> int:
    """Close open reservations past their expiry (see migration 0005)."""
    return conn.execute(text("SELECT budget_expire_stale_reservations()")).scalar_one()
