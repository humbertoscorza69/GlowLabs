"""Brand assets: upload, list, metadata and authorized download.

The upload body is the raw file (not a multipart form), read as a stream into
a staging file so memory use does not depend on the file size. The file name
arrives percent-encoded in ``X-Filename`` and is stored as metadata only.

Every statement runs under the tenant context set by ``require_org``; the
storage path is derived from that same verified organization, so a row or a
file of another organization cannot be reached by changing an ID.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import datetime
from typing import BinaryIO
from urllib.parse import quote, unquote
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import text

from glowlabs.api.deps import OrgContext, require_org
from glowlabs.api.errors import ApiError, not_found
from glowlabs.jobs.queue import audit
from glowlabs.storage.local import CHUNK_BYTES, LocalAssetStore, StagedUpload, StorageError, TooLarge
from glowlabs.storage.sniff import check_upload, clean_filename

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["assets"])

_COLUMNS = "id, organization_id, brand_id, original_filename, media_type, size_bytes, sha256, created_at"


class AssetOut(BaseModel):
    id: UUID
    organization_id: UUID
    brand_id: UUID
    original_filename: str
    media_type: str
    size_bytes: int
    sha256: str
    created_at: datetime


class AssetList(BaseModel):
    items: list[AssetOut]


def _too_large(limit: int) -> ApiError:
    return ApiError(413, "upload_too_large", f"The file exceeds the limit of {limit} bytes.",
                    details=[{"field": "file", "code": "too_large"}])


def _require_brand(ctx: OrgContext, brand_id: UUID) -> None:
    if not ctx.conn.execute(text("SELECT 1 FROM brands WHERE id = :id"), {"id": brand_id}).scalar():
        raise not_found("brand_not_found")


@router.get("/brands/{brand_id}/assets", response_model=AssetList)
def list_assets(brand_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("asset:read")
    _require_brand(ctx, brand_id)
    rows = ctx.conn.execute(
        text(f"SELECT {_COLUMNS} FROM assets WHERE brand_id = :brand ORDER BY created_at DESC, id"),
        {"brand": brand_id},
    ).mappings().all()
    return {"items": [dict(r) for r in rows]}


async def _receive(request: Request, staged: StagedUpload) -> bool:
    """Stream the body into the staging file. Returns False if it was too
    large; the rest of the body is then read and thrown away, so the client
    gets a clean answer instead of a broken connection."""
    fits = True
    async for chunk in request.stream():
        if not chunk or not fits:
            continue
        try:
            await run_in_threadpool(staged.write, chunk)
        except TooLarge:
            fits = False
            staged.discard()
    return fits


def _store(ctx: OrgContext, store: LocalAssetStore, staged: StagedUpload, brand_id: UUID,
           filename: str, media_type: str) -> dict:
    asset_id = uuid.uuid4()
    store.finalize(staged, ctx.org_id, asset_id)
    try:
        row = ctx.conn.execute(
            text(
                "INSERT INTO assets (id, organization_id, brand_id, original_filename, media_type,"
                " size_bytes, sha256, created_by)"
                " VALUES (:id, :org, :brand, :name, :type, :size, :sha, :uid)"
                f" RETURNING {_COLUMNS}"
            ),
            {"id": asset_id, "org": ctx.org_id, "brand": brand_id, "name": filename,
             "type": media_type, "size": staged.size, "sha": staged.sha256, "uid": ctx.user_id},
        ).mappings().one()
        audit(
            ctx.conn, org_id=ctx.org_id, actor_user_id=ctx.user_id, actor_label=ctx.email,
            action="asset.uploaded", entity_type="asset", entity_id=asset_id,
            data={"brand_id": str(brand_id), "media_type": media_type, "size_bytes": staged.size,
                  "sha256": staged.sha256},
        )
    except Exception:
        # No row was written: the file must not stay behind as a visible asset.
        store.remove_uncommitted(ctx.org_id, asset_id)
        raise
    return dict(row)


@router.post("/brands/{brand_id}/assets", status_code=201, response_model=AssetOut)
async def upload_asset(brand_id: UUID, request: Request, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("asset:write")
    await run_in_threadpool(_require_brand, ctx, brand_id)
    limit: int = request.app.state.settings.upload_max_bytes
    declared_length = request.headers.get("content-length")
    if declared_length and declared_length.isdigit() and int(declared_length) > limit:
        raise _too_large(limit)  # refused before reading anything
    filename = clean_filename(unquote(request.headers.get("x-filename", "")))

    store: LocalAssetStore = request.app.state.store
    try:
        staged = await run_in_threadpool(store.stage, limit)
    except StorageError as exc:
        raise ApiError(500, exc.code, "The file could not be stored.") from exc
    try:
        if not await _receive(request, staged):
            raise _too_large(limit)
        if staged.size == 0:
            raise ApiError(422, "validation_error", "The upload is empty.",
                           details=[{"field": "file", "code": "empty_upload"}])
        media_type, problem = check_upload(staged.head, filename, request.headers.get("content-type"))
        if problem:
            raise ApiError(415, problem, "This kind of file is not accepted.",
                           details=[{"field": "file", "code": problem}])
        return await run_in_threadpool(_store, ctx, store, staged, brand_id, filename, media_type)
    except StorageError as exc:
        raise ApiError(500, exc.code, "The file could not be stored.") from exc
    finally:
        # After finalize the staging file is gone and this does nothing. On any
        # failure or interruption (client disconnect included) it removes the
        # partial file.
        await run_in_threadpool(staged.discard)


def _require_asset(ctx: OrgContext, asset_id: UUID) -> dict:
    row = ctx.conn.execute(
        text(f"SELECT {_COLUMNS} FROM assets WHERE id = :id"), {"id": asset_id}
    ).mappings().first()
    if row is None:
        raise not_found("asset_not_found")
    return dict(row)


@router.get("/assets/{asset_id}", response_model=AssetOut)
def get_asset(asset_id: UUID, ctx: OrgContext = Depends(require_org)) -> dict:
    ctx.require("asset:read")
    return _require_asset(ctx, asset_id)


def _chunks(handle: BinaryIO) -> Iterator[bytes]:
    with handle:
        while chunk := handle.read(CHUNK_BYTES):
            yield chunk


@router.get("/assets/{asset_id}/content")
def download_asset(asset_id: UUID, request: Request, ctx: OrgContext = Depends(require_org)) -> StreamingResponse:
    """The original bytes, always as a download: never rendered or executed by
    the browser, never cached, never reachable without this authorization."""
    ctx.require("asset:read")
    asset = _require_asset(ctx, asset_id)
    store: LocalAssetStore = request.app.state.store
    try:
        handle = store.open(ctx.org_id, asset_id)
    except StorageError as exc:
        raise ApiError(500, exc.code, "The stored file is not available.", retryable=False) from exc
    audit(
        ctx.conn, org_id=ctx.org_id, actor_user_id=ctx.user_id, actor_label=ctx.email,
        action="asset.downloaded", entity_type="asset", entity_id=asset_id,
        data={"brand_id": str(asset["brand_id"])},
    )
    ascii_name = asset["original_filename"].encode("ascii", "replace").decode().replace('"', "_")
    return StreamingResponse(
        _chunks(handle),
        media_type=asset["media_type"],
        headers={
            "Content-Length": str(asset["size_bytes"]),
            "Content-Disposition": (
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(asset['original_filename'])}"
            ),
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, no-store",
            "X-Asset-SHA256": asset["sha256"],
        },
    )
