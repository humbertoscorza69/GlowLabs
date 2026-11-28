"""Brands. Every statement runs under the tenant context set by ``require_org``;
a brand ID from another organization is simply invisible (404)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from glowlabs.api.deps import OrgContext, require_org
from glowlabs.api.errors import ApiError, not_found
from glowlabs.api.schemas import BrandCreate, BrandUpdate
from glowlabs.api.schemas_out import BrandList, BrandOut
from glowlabs.jobs.queue import audit

router = APIRouter(prefix="/api/v1/orgs/{org_id}/brands", tags=["brands"])

_EDITABLE = (
    "name",
    "industry",
    "description",
    "audience",
    "primary_locale",
    "website_url",
    "instagram_handle",
)


@router.get("", response_model=BrandList)
def list_brands(ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("brand:read")
    rows = ctx.conn.execute(text("SELECT * FROM brands ORDER BY name, id")).mappings().all()
    return {"items": [dict(r) for r in rows]}


@router.post("", status_code=201, response_model=BrandOut)
def create_brand(body: BrandCreate, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("brand:write")
    values = body.model_dump()
    try:
        with ctx.conn.begin_nested():
            row = ctx.conn.execute(
                text(
                    "INSERT INTO brands (organization_id, name, slug, industry, description,"
                    " audience, primary_locale, website_url, instagram_handle, created_by)"
                    " VALUES (:org, :name, :slug, :industry, :description, :audience,"
                    " :primary_locale, :website_url, :instagram_handle, :uid) RETURNING *"
                ),
                {**values, "org": ctx.org_id, "uid": ctx.user_id},
            ).mappings().one()
    except IntegrityError as exc:
        raise ApiError(
            409,
            "brand_slug_taken",
            "A brand with this slug already exists.",
            details=[{"field": "slug", "code": "already_exists"}],
        ) from exc
    audit(
        ctx.conn,
        org_id=ctx.org_id,
        actor_user_id=ctx.user_id,
        actor_label=ctx.email,
        action="brand.created",
        entity_type="brand",
        entity_id=row["id"],
        data={"slug": row["slug"]},
    )
    return dict(row)


@router.get("/{brand_id}", response_model=BrandOut)
def get_brand(brand_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("brand:read")
    row = ctx.conn.execute(
        text("SELECT * FROM brands WHERE id = :id"), {"id": brand_id}
    ).mappings().first()
    if row is None:
        raise not_found("brand_not_found")
    return dict(row)


@router.patch("/{brand_id}", response_model=BrandOut)
def update_brand(
    brand_id: UUID, body: BrandUpdate, response: Response, ctx: OrgContext = Depends(require_org)
) -> dict:
    ctx.require("brand:write")
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if k in _EDITABLE}
    if not changes:
        raise ApiError(422, "validation_error", "No fields to update.",
                       details=[{"field": "", "code": "no_changes"}])
    assignments = ", ".join(f"{column} = :{column}" for column in changes)  # allow-listed names
    row = ctx.conn.execute(
        text(
            f"UPDATE brands SET {assignments}, version = version + 1, updated_at = now()"
            " WHERE id = :id AND version = :expected RETURNING *"
        ),
        {**changes, "id": brand_id, "expected": body.version},
    ).mappings().first()
    if row is None:
        exists = ctx.conn.execute(
            text("SELECT 1 FROM brands WHERE id = :id"), {"id": brand_id}
        ).scalar()
        if not exists:
            raise not_found("brand_not_found")
        raise ApiError(409, "version_conflict", "The brand was changed by someone else.")
    audit(
        ctx.conn,
        org_id=ctx.org_id,
        actor_user_id=ctx.user_id,
        actor_label=ctx.email,
        action="brand.updated",
        entity_type="brand",
        entity_id=brand_id,
        data={"fields": sorted(changes), "version": row["version"]},
    )
    return dict(row)
