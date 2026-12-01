"""Internal budget view and management (owners and admins). Reservations are
created by metered operations, not through this API; here they can be listed
and, when their outcome is unknown, resolved by a person. See docs/budgets.md."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from glowlabs.api.deps import OrgContext, require_org
from glowlabs.api.errors import ApiError, not_found
from glowlabs.api.schemas import _Strict
from glowlabs.budgets import service
from glowlabs.budgets.service import Actor
from glowlabs.jobs.queue import audit

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["budgets"])

Category = Literal[*service.CATEGORIES]
ReservationStatus = Literal["reserved", "settled", "released", "reconciliation_required"]
_Money = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=6)]


class BudgetCreate(_Strict):
    category: Category
    provider: str | None = Field(default=None, max_length=60, pattern=r"^[a-z0-9]+([._-][a-z0-9]+)*$")
    # Any day of the month; stored as the first day.
    period_month: date
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    limit_amount: _Money


class BudgetUpdate(_Strict):
    version: int = Field(ge=1)
    limit_amount: _Money | None = None
    status: Literal["active", "closed"] | None = None


class ReservationResolve(_Strict):
    resolution: Literal["settled", "released"]
    # Required for "settled": the charge the provider actually made.
    actual_amount: _Money | None = None
    note: str = Field(min_length=3, max_length=500)

    @model_validator(mode="after")
    def _amount_matches_resolution(self) -> ReservationResolve:
        if (self.resolution == "settled") != (self.actual_amount is not None):
            raise ValueError("actual_amount is required for 'settled' and not accepted otherwise")
        return self


class BudgetOut(BaseModel):
    id: UUID
    organization_id: UUID
    category: Category
    provider: str | None
    period_month: date
    currency: str
    status: Literal["active", "closed"]
    version: int
    created_at: datetime
    updated_at: datetime
    limit_amount: Decimal
    # Actual charges reported by providers (settled reservations).
    actual_settled: Decimal
    # Estimates still held by open reservations. Not charges.
    reserved_estimate: Decimal
    # Estimates held by reservations whose charge is unknown. Not charges, not zero.
    unresolved_estimate: Decimal
    released_estimate: Decimal
    # limit - actual_settled - reserved_estimate - unresolved_estimate
    available: Decimal
    over_limit: bool
    reserved_count: int
    unresolved_count: int
    settled_count: int
    released_count: int


class BudgetList(BaseModel):
    items: list[BudgetOut]


class ReservationOut(BaseModel):
    id: UUID
    budget_id: UUID
    job_id: UUID | None
    description: str | None
    status: ReservationStatus
    # The one identity the provider was (or would have been) given for this
    # operation: what to search for in the provider's own records. Assigned by
    # the database, never changed, never inferred.
    provider_operation_id: str
    # reservation_v1: unique to this reservation in the whole installation.
    # legacy_operation_key: written before migration 0007; the identity is the
    # caller's key, which another organization may have used as well.
    provider_identity_scheme: Literal["reservation_v1", "legacy_operation_key"]
    # Version of the stored request fingerprint; null for a legacy reservation,
    # whose request was never recorded.
    request_fingerprint_version: Literal["v1", "v2"] | None
    currency: str
    amount_reserved: Decimal
    # Null means unknown or not charged (see status and resolution_reason),
    # never zero.
    actual_amount: Decimal | None
    # Null: the operation was never handed to the provider.
    dispatched_at: datetime | None
    resolution_reason: str | None
    resolution_note: str | None
    actor_label: str
    expires_at: datetime
    created_at: datetime
    closed_at: datetime | None


class ReservationList(BaseModel):
    items: list[ReservationOut]


class LedgerEntryOut(BaseModel):
    id: UUID
    reservation_id: UUID
    entry_type: Literal["reserved", "dispatched", "settled", "released", "reconciliation_required"]
    amount: Decimal | None
    amount_kind: Literal["estimate", "actual"] | None
    currency: str | None
    reason: str | None
    actor_label: str
    created_at: datetime


class LedgerList(BaseModel):
    items: list[LedgerEntryOut]


def _budget_out(ctx: OrgContext, row) -> dict:
    data = {**dict(row), **service.summary(ctx.conn, row["id"])}
    data["over_limit"] = data["available"] < 0
    return data


def _reservation_out(row) -> dict:
    data = dict(row)
    fingerprint = data.get("request_fingerprint")
    data["request_fingerprint_version"] = fingerprint.split(":", 1)[0] if fingerprint else None
    return data


def _require_budget(ctx: OrgContext, budget_id: UUID):
    row = ctx.conn.execute(
        text("SELECT * FROM budgets WHERE id = :id"), {"id": budget_id}
    ).mappings().first()
    if row is None:
        raise not_found("budget_not_found")
    return row


def _audit(ctx: OrgContext, action: str, budget, data: dict) -> None:
    audit(
        ctx.conn, org_id=ctx.org_id, actor_user_id=ctx.user_id, actor_label=ctx.email,
        action=action, entity_type="budget", entity_id=budget["id"],
        data={"category": budget["category"], "provider": budget["provider"],
              "period_month": budget["period_month"].isoformat(), **data},
    )


@router.get("/budgets", response_model=BudgetList)
def list_budgets(ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("budget:read")
    rows = ctx.conn.execute(
        text("SELECT * FROM budgets ORDER BY period_month DESC, category, provider NULLS FIRST, id")
    ).mappings().all()
    return {"items": [_budget_out(ctx, r) for r in rows]}


@router.post("/budgets", status_code=201, response_model=BudgetOut)
def create_budget(body: BudgetCreate, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("budget:write")
    values = body.model_dump()
    values["period_month"] = body.period_month.replace(day=1)
    try:
        with ctx.conn.begin_nested():
            row = ctx.conn.execute(
                text(
                    "INSERT INTO budgets (organization_id, category, provider, period_month,"
                    " currency, limit_amount, created_by)"
                    " VALUES (:org, :category, :provider, :period_month, :currency, :limit_amount, :uid)"
                    " RETURNING *"
                ),
                {**values, "org": ctx.org_id, "uid": ctx.user_id},
            ).mappings().one()
    except IntegrityError as exc:
        raise ApiError(409, "budget_exists", "A budget for this scope and month already exists.",
                       details=[{"field": "period_month", "code": "already_exists"}]) from exc
    _audit(ctx, "budget.created", row, {"limit_amount": str(row["limit_amount"]), "currency": row["currency"]})
    return _budget_out(ctx, row)


@router.patch("/budgets/{budget_id}", response_model=BudgetOut)
def update_budget(budget_id: UUID, body: BudgetUpdate, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("budget:write")
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items()
               if k in ("limit_amount", "status") and v is not None}
    if not changes:
        raise ApiError(422, "validation_error", "No fields to update.",
                       details=[{"field": "", "code": "no_changes"}])
    _require_budget(ctx, budget_id)
    assignments = ", ".join(f"{column} = :{column}" for column in changes)  # allow-listed names
    row = ctx.conn.execute(
        text(
            f"UPDATE budgets SET {assignments}, version = version + 1, updated_at = now()"
            " WHERE id = :id AND version = :expected RETURNING *"
        ),
        {**changes, "id": budget_id, "expected": body.version},
    ).mappings().first()
    if row is None:
        raise ApiError(409, "version_conflict", "The budget was changed by someone else.")
    _audit(ctx, "budget.updated", row, {k: str(v) for k, v in changes.items()})
    return _budget_out(ctx, row)


@router.get("/budgets/{budget_id}/reservations", response_model=ReservationList)
def list_reservations(
    budget_id: UUID,
    ctx: OrgContext = Depends(require_org),
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    ctx.require("budget:read")
    _require_budget(ctx, budget_id)
    rows = ctx.conn.execute(
        text(
            "SELECT * FROM budget_reservations WHERE budget_id = :id"
            " ORDER BY created_at DESC, id LIMIT :limit"
        ),
        {"id": budget_id, "limit": limit},
    ).mappings().all()
    return {"items": [_reservation_out(r) for r in rows]}


@router.get("/budgets/{budget_id}/ledger", response_model=LedgerList)
def list_ledger(
    budget_id: UUID,
    ctx: OrgContext = Depends(require_org),
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict:
    ctx.require("budget:read")
    _require_budget(ctx, budget_id)
    rows = ctx.conn.execute(
        text(
            "SELECT * FROM budget_ledger WHERE budget_id = :id ORDER BY created_at DESC, id LIMIT :limit"
        ),
        {"id": budget_id, "limit": limit},
    ).mappings().all()
    return {"items": [dict(r) for r in rows]}


@router.post("/budget-reservations/{reservation_id}/resolve", response_model=ReservationOut)
def resolve_reservation(
    reservation_id: UUID, body: ReservationResolve, ctx: OrgContext = Depends(require_org)
) -> dict:
    """A person records what really happened to a reservation whose charge is
    unknown: the actual amount, or a confirmation that nothing was charged."""
    ctx.require("budget:write")
    current = ctx.conn.execute(
        text("SELECT status FROM budget_reservations WHERE id = :id FOR UPDATE"), {"id": reservation_id}
    ).scalar()
    if current is None:
        raise not_found("reservation_not_found")
    if current != "reconciliation_required":
        raise ApiError(409, "reservation_not_awaiting_reconciliation",
                       "Only a reservation awaiting reconciliation can be resolved.")
    actor = Actor(label=ctx.email, user_id=ctx.user_id)
    if body.resolution == "settled":
        return _reservation_out(
            service.settle(ctx.conn, reservation_id, body.actual_amount, actor, note=body.note))
    return _reservation_out(service.release(
        ctx.conn, reservation_id, "confirmed_no_charge", actor, confirmed_no_charge=True, note=body.note
    ))
