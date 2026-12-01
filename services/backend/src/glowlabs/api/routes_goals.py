"""Brand goals. Every statement runs under the tenant context set by
``require_org``: a brand or goal of another organization is invisible (404).
The goal is always addressed through its brand, and both must match."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import text

from glowlabs.api.deps import AuthContext, OrgContext, require_org, require_session
from glowlabs.api.errors import ApiError, not_found
from glowlabs.api.schemas import GoalCreate, GoalList, GoalOut, GoalUpdate, VersionOnly
from glowlabs.api.schemas_out import GoalRules
from glowlabs.domain.goals import GOAL_FIELDS, goal_issues, goal_rules
from glowlabs.jobs.queue import audit

router = APIRouter(prefix="/api/v1/orgs/{org_id}/brands/{brand_id}/goals", tags=["goals"])
rules_router = APIRouter(prefix="/api/v1", tags=["goals"])


@rules_router.get("/goal-rules", response_model=GoalRules)
def get_goal_rules(_: AuthContext = Depends(require_session)) -> dict:
    return goal_rules()


def _require_brand(ctx: OrgContext, brand_id: UUID) -> None:
    if not ctx.conn.execute(text("SELECT 1 FROM brands WHERE id = :id"), {"id": brand_id}).scalar():
        raise not_found("brand_not_found")


def _check(goal: dict[str, Any]) -> None:
    issues = goal_issues(goal)
    if issues:
        raise ApiError(422, "validation_error", "Goal values are not consistent.", details=issues)


def _audit(ctx: OrgContext, action: str, goal: dict[str, Any], data: dict[str, Any]) -> None:
    audit(
        ctx.conn,
        org_id=ctx.org_id,
        actor_user_id=ctx.user_id,
        actor_label=ctx.email,
        action=action,
        entity_type="goal",
        entity_id=goal["id"],
        data={"brand_id": str(goal["brand_id"]), "version": goal["version"], **data},
    )


@router.get("", response_model=GoalList)
def list_goals(
    brand_id: UUID, include_archived: bool = False, ctx: OrgContext = Depends(require_org)
) -> dict:
    ctx.require("goal:read")
    _require_brand(ctx, brand_id)
    rows = ctx.conn.execute(
        text(
            "SELECT * FROM brand_goals WHERE brand_id = :brand"
            " AND (:archived OR status <> 'archived') ORDER BY due_on, created_at, id"
        ),
        {"brand": brand_id, "archived": include_archived},
    ).mappings().all()
    return {"items": [dict(r) for r in rows]}


@router.post("", status_code=201, response_model=GoalOut)
def create_goal(brand_id: UUID, body: GoalCreate, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("goal:write")
    _require_brand(ctx, brand_id)
    values = body.model_dump()
    _check(values)
    columns = ", ".join(GOAL_FIELDS)
    placeholders = ", ".join(f":{name}" for name in GOAL_FIELDS)
    row = ctx.conn.execute(
        text(
            f"INSERT INTO brand_goals (organization_id, brand_id, created_by, {columns})"
            f" VALUES (:org, :brand, :uid, {placeholders}) RETURNING *"
        ),
        {**values, "org": ctx.org_id, "brand": brand_id, "uid": ctx.user_id},
    ).mappings().one()
    goal = dict(row)
    _audit(ctx, "goal.created", goal, {"metric": goal["metric"], "goal_type": goal["goal_type"]})
    return goal


def _locked_goal(ctx: OrgContext, brand_id: UUID, goal_id: UUID, expected_version: int) -> dict:
    """Lock the goal and verify the caller saw its latest version."""
    row = ctx.conn.execute(
        text("SELECT * FROM brand_goals WHERE id = :id AND brand_id = :brand FOR UPDATE"),
        {"id": goal_id, "brand": brand_id},
    ).mappings().first()
    if row is None:
        raise not_found("goal_not_found")
    if row["version"] != expected_version:
        raise ApiError(409, "version_conflict", "The goal was changed by someone else.")
    if row["status"] == "archived":
        raise ApiError(409, "goal_archived", "An archived goal cannot be changed.")
    return dict(row)


@router.get("/{goal_id}", response_model=GoalOut)
def get_goal(brand_id: UUID, goal_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("goal:read")
    row = ctx.conn.execute(
        text("SELECT * FROM brand_goals WHERE id = :id AND brand_id = :brand"),
        {"id": goal_id, "brand": brand_id},
    ).mappings().first()
    if row is None:
        raise not_found("goal_not_found")
    return dict(row)


@router.patch("/{goal_id}", response_model=GoalOut)
def update_goal(
    brand_id: UUID, goal_id: UUID, body: GoalUpdate, ctx: OrgContext = Depends(require_org)
) -> dict:
    ctx.require("goal:write")
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if k in GOAL_FIELDS}
    if not changes:
        raise ApiError(422, "validation_error", "No fields to update.",
                       details=[{"field": "", "code": "no_changes"}])
    current = _locked_goal(ctx, brand_id, goal_id, body.version)
    for required in ("name", "goal_type", "metric", "data_source", "unit", "direction",
                     "target_value", "starts_on", "due_on", "status"):
        if required in changes and changes[required] is None:
            raise ApiError(422, "validation_error", "A required value was cleared.",
                           details=[{"field": required, "code": "missing"}])
    _check({**current, **changes})
    assignments = ", ".join(f"{column} = :{column}" for column in changes)  # allow-listed names
    row = ctx.conn.execute(
        text(
            f"UPDATE brand_goals SET {assignments}, version = version + 1, updated_at = now()"
            " WHERE id = :id RETURNING *"
        ),
        {**changes, "id": goal_id},
    ).mappings().one()
    goal = dict(row)
    _audit(ctx, "goal.updated", goal, {"fields": sorted(changes)})
    return goal


@router.post("/{goal_id}/archive", response_model=GoalOut)
def archive_goal(
    brand_id: UUID, goal_id: UUID, body: VersionOnly, ctx: OrgContext = Depends(require_org)
) -> dict:
    ctx.require("goal:write")
    current = _locked_goal(ctx, brand_id, goal_id, body.version)
    row = ctx.conn.execute(
        text(
            "UPDATE brand_goals SET status = 'archived', archived_at = now(),"
            " version = version + 1, updated_at = now() WHERE id = :id RETURNING *"
        ),
        {"id": goal_id},
    ).mappings().one()
    goal = dict(row)
    _audit(ctx, "goal.archived", goal, {"previous_status": current["status"]})
    return goal
