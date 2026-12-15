"""Agency decision on a connection replacement a client made through a link
(``glowlabs.instagram.replacements``, docs/instagram.md).

Approve applies it as the brand's connection with the same rule as a new
authorization: what was read for the previous account is deleted. It is
refused (409, nothing changed) when the replacement is gone or expired, when
the connection changed after the client authorized, or while a history
import of the current account is active (``instagram_import_active``: the
agency cancels the import first; a running quick sync needs nothing, its
result names the old account and is discarded). Reject deletes it, token
included.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request

from glowlabs.api.deps import OrgContext, require_org
from glowlabs.api.routes_instagram import _connection, _require_brand, _view
from glowlabs.api.schemas_instagram import InstagramConnectionOut
from glowlabs.instagram import replacements
from glowlabs.instagram.grants import lock_brand

router = APIRouter(prefix="/api/v1/orgs/{org_id}/brands/{brand_id}/instagram/pending-replacement",
                   tags=["instagram"])


@router.post("/{replacement_id}/approve", response_model=InstagramConnectionOut)
def approve_replacement(brand_id: UUID, replacement_id: UUID, request: Request,
                        ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("instagram:connect")
    _require_brand(ctx, brand_id)
    lock_brand(ctx.conn, brand_id)
    replacements.approve(ctx.conn, org_id=ctx.org_id, brand_id=brand_id, replacement_id=replacement_id,
                         user_id=ctx.user_id, email=ctx.email)
    return _view(request, _connection(ctx.conn, brand_id), brand_id, replacements.view(ctx.conn, brand_id))


@router.post("/{replacement_id}/reject", response_model=InstagramConnectionOut)
def reject_replacement(brand_id: UUID, replacement_id: UUID, request: Request,
                       ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("instagram:connect")
    _require_brand(ctx, brand_id)
    lock_brand(ctx.conn, brand_id)
    replacements.reject(ctx.conn, org_id=ctx.org_id, brand_id=brand_id, replacement_id=replacement_id,
                        user_id=ctx.user_id, email=ctx.email)
    return _view(request, _connection(ctx.conn, brand_id), brand_id, replacements.view(ctx.conn, brand_id))
