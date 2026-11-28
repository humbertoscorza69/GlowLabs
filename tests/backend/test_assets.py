"""Asset storage: upload, authorized download, immutability, content checks,
size limit, interrupted uploads, path safety and tenant isolation. All files
are synthetic and live in a throwaway storage root."""

import asyncio
import hashlib
import os
import stat
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from starlette.requests import ClientDisconnect

from conftest import scalar
from glowlabs.api import routes_assets
from glowlabs.api.deps import OrgContext
from glowlabs.config import REPO_ROOT, Settings
from glowlabs.db.engine import tenant_tx
from glowlabs.storage.sniff import clean_filename, detect_media_type

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 8
LIMIT = 64 * 1024  # upload_max_bytes in the test settings


def _upload(client, ids, data, name="photo.png", ctype="image/png", org="org_a", brand="brand_a", **kwargs):
    return client.post(
        f"/api/v1/orgs/{ids[org]}/brands/{ids[brand]}/assets",
        content=data, headers={"X-Filename": quote(name), "Content-Type": ctype}, **kwargs,
    )


def _files(root: Path, area: str) -> list[Path]:
    base = root / area
    return sorted(p for p in base.rglob("*") if p.is_file()) if base.exists() else []


@pytest.fixture
def root(settings) -> Path:
    return settings.storage_path


@pytest.fixture(autouse=True)
def _empty_storage(root):
    """Each test starts with no files, like it starts with fresh rows."""
    for path in _files(root, "assets") + _files(root, "staging"):
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        path.unlink()


def test_upload_list_and_download_roundtrip(alice, ids, root, owner_engine):
    created = _upload(alice, ids, PNG)
    assert created.status_code == 201, created.text
    asset = created.json()
    digest = hashlib.sha256(PNG).hexdigest()
    assert (asset["original_filename"], asset["media_type"], asset["size_bytes"], asset["sha256"]) == (
        "photo.png", "image/png", len(PNG), digest)
    assert asset["brand_id"] == str(ids["brand_a"]) and asset["created_at"]

    org = ids["org_a"]
    listed = alice.get(f"/api/v1/orgs/{org}/brands/{ids['brand_a']}/assets").json()["items"]
    assert listed == [asset] and alice.get(f"/api/v1/orgs/{org}/assets/{asset['id']}").json() == asset

    download = alice.get(f"/api/v1/orgs/{org}/assets/{asset['id']}/content")
    assert download.status_code == 200 and download.content == PNG
    assert download.headers["content-type"] == "image/png"
    assert download.headers["content-disposition"].startswith('attachment; filename="photo.png"')
    assert download.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in download.headers["content-security-policy"]
    assert download.headers["cache-control"] == "private, no-store"

    # One file, named by IDs only, read-only, with the original bytes.
    stored = _files(root, "assets")
    assert stored == [root / "assets" / str(org) / asset["id"]]
    assert stored[0].read_bytes() == PNG and not os.access(stored[0], os.W_OK)
    assert _files(root, "staging") == []
    with owner_engine.connect() as conn:
        actions = conn.execute(text("SELECT action FROM audit_events WHERE entity_id = :a ORDER BY created_at"),
                               {"a": asset["id"]}).scalars().all()
    assert actions == ["asset.uploaded", "asset.downloaded"]


@pytest.mark.parametrize(
    ("sent", "stored"),
    [
        ("..\\..\\Windows\\evil.png", "evil.png"),
        ("../../../etc/passwd.png", "passwd.png"),
        ("C:\\Users\\someone\\Ñandú café.png", "Ñandú café.png"),
        ("report\x00\r\n.png", "report.png"),
        ("a" * 400 + ".png", "a" * 251 + ".png"),
    ],
)
def test_file_name_is_metadata_and_never_a_path(alice, ids, root, sent, stored):
    asset = _upload(alice, ids, PNG, name=sent).json()
    assert asset["original_filename"] == stored
    # The only file created is named by the asset ID, inside the tenant's directory.
    assert _files(root, "assets") == [root / "assets" / str(ids["org_a"]) / asset["id"]]
    download = alice.get(f"/api/v1/orgs/{ids['org_a']}/assets/{asset['id']}/content")
    assert download.content == PNG and quote(stored) in download.headers["content-disposition"]


def test_other_tenant_cannot_reach_an_asset_by_any_identifier(alice, bob, ids, root, app_engine, owner_engine):
    asset = _upload(alice, ids, PNG).json()
    a, b = ids["org_a"], ids["org_b"]
    for response in (
        bob.get(f"/api/v1/orgs/{a}/assets/{asset['id']}"),
        bob.get(f"/api/v1/orgs/{a}/assets/{asset['id']}/content"),
        bob.get(f"/api/v1/orgs/{a}/brands/{ids['brand_a']}/assets"),
        bob.get(f"/api/v1/orgs/{b}/assets/{asset['id']}"),
        bob.get(f"/api/v1/orgs/{b}/assets/{asset['id']}/content"),
        bob.get(f"/api/v1/orgs/{b}/brands/{ids['brand_a']}/assets"),
        _upload(bob, ids, PNG, org="org_b", brand="brand_a"),
        _upload(bob, ids, PNG, org="org_a", brand="brand_a"),
    ):
        assert response.status_code == 404, response.text
    assert bob.get(f"/api/v1/orgs/{b}/brands/{ids['brand_b']}/assets").json()["items"] == []

    # Identical bytes from another tenant: a normal, separate asset. Nothing in
    # the answer says the content already exists, and no file is shared.
    twin = _upload(bob, ids, PNG, org="org_b", brand="brand_b")
    assert twin.status_code == 201 and twin.json()["id"] != asset["id"]
    assert set(twin.json()) == set(asset)
    assert len(_files(root, "assets")) == 2
    assert (root / "assets" / str(b) / twin.json()["id"]).exists()

    with tenant_tx(app_engine, org_id=b) as conn:
        assert conn.execute(text("SELECT id FROM assets")).scalars().all() == [__import__("uuid").UUID(twin.json()["id"])]
        assert conn.execute(text("SELECT count(*) FROM assets WHERE sha256 = :s AND organization_id = :o"),
                            {"s": asset["sha256"], "o": a}).scalar() == 0
    with app_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM assets")).scalar() == 0
    assert scalar(owner_engine, "SELECT count(*) FROM assets") == 2


def test_oversized_uploads_fail_cleanly(alice, ids, root, owner_engine):
    exact = _upload(alice, ids, PNG[:8] + b"\x00" * (LIMIT - 8))
    assert exact.status_code == 201 and exact.json()["size_bytes"] == LIMIT

    declared = _upload(alice, ids, PNG[:8] + b"\x00" * LIMIT)  # Content-Length says too big
    assert declared.status_code == 413 and declared.json()["error"]["code"] == "upload_too_large"

    def chunks():  # no Content-Length: the limit is enforced while streaming
        yield PNG[:8]
        for _ in range(40):
            yield b"\x00" * 4096

    streamed = _upload(alice, ids, chunks())
    assert streamed.status_code == 413 and streamed.json()["error"]["code"] == "upload_too_large"
    assert _files(root, "staging") == [] and len(_files(root, "assets")) == 1
    assert scalar(owner_engine, "SELECT count(*) FROM assets") == 1


@pytest.mark.parametrize(
    ("data", "name", "ctype", "status", "code"),
    [
        (b"", "photo.png", "image/png", 422, "validation_error"),
        (b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64, "photo.png", "image/png", 415, "unsupported_media_type"),
        (b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64, "setup.exe", "application/octet-stream", 415, "unsupported_media_type"),
        (b"PK\x03\x04" + b"\x00" * 64, "archive.zip", "application/zip", 415, "unsupported_media_type"),
        (PNG, "photo.jpg", "image/jpeg", 415, "media_type_mismatch"),
        (PNG, "photo.png", "image/jpeg", 415, "media_type_mismatch"),
        (PNG, "photo", "image/png", 415, "media_type_mismatch"),
        (PNG, "photo.png.exe", "image/png", 415, "media_type_mismatch"),
        (b"<html><script>alert(1)</script></html>", "page.html", "text/html", 415, "media_type_mismatch"),
        (b"<svg xmlns='http://www.w3.org/2000/svg' onload='x()'/>", "logo.svg", "image/svg+xml", 415, "media_type_mismatch"),
    ],
)
def test_invalid_uploads_are_rejected_and_leave_nothing(alice, ids, root, owner_engine, data, name, ctype, status, code):
    response = _upload(alice, ids, data, name=name, ctype=ctype)
    assert response.status_code == status and response.json()["error"]["code"] == code
    assert _files(root, "staging") == [] and _files(root, "assets") == []
    assert scalar(owner_engine, "SELECT count(*) FROM assets") == 0


def test_type_comes_from_content_when_the_browser_does_not_know_it(alice, ids):
    notes = _upload(alice, ids, "Guion: café ☕\n".encode(), name="guion.md", ctype="application/octet-stream")
    assert notes.status_code == 201 and notes.json()["media_type"] == "text/plain"


def test_originals_cannot_be_changed_or_deleted(alice, ids, root, app_engine):
    asset = _upload(alice, ids, PNG).json()
    for statement in ("UPDATE assets SET sha256 = repeat('0', 64)", "UPDATE assets SET original_filename = 'x'",
                      "DELETE FROM assets"):
        with pytest.raises(DBAPIError, match="permission denied"), tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
            conn.execute(text(statement))
    stored = root / "assets" / str(ids["org_a"]) / asset["id"]
    with pytest.raises(PermissionError):
        stored.write_bytes(b"tampered")
    download = alice.get(f"/api/v1/orgs/{ids['org_a']}/assets/{asset['id']}/content")
    assert hashlib.sha256(download.content).hexdigest() == asset["sha256"]


def _direct_upload(app, app_engine, ids, stream):
    """Call the upload endpoint with a hand-made request, to control the body
    stream (the HTTP test client buffers bodies before the server sees them)."""
    request = SimpleNamespace(
        app=app, stream=stream,
        headers={"x-filename": "photo.png", "content-type": "image/png"},
    )
    with tenant_tx(app_engine, org_id=ids["org_a"]) as conn:
        ctx = OrgContext(conn=conn, user_id=ids["users"]["owner@aurora.test"],
                         email="owner@aurora.test", org_id=ids["org_a"], role="owner")
        return asyncio.run(routes_assets.upload_asset(ids["brand_a"], request, ctx))


def test_interrupted_upload_leaves_no_partial_asset(app, app_engine, ids, root, owner_engine):
    async def broken_stream():
        yield PNG[:1000]
        yield PNG[1000:1500]
        raise ClientDisconnect()

    with pytest.raises(ClientDisconnect):
        _direct_upload(app, app_engine, ids, broken_stream)
    assert _files(root, "staging") == [] and _files(root, "assets") == []
    assert scalar(owner_engine, "SELECT count(*) FROM assets") == 0


def test_database_failure_after_the_file_was_stored_removes_the_file(
    app, app_engine, ids, root, owner_engine, monkeypatch
):
    async def stream():
        yield PNG

    def failing_audit(*args, **kwargs):
        raise RuntimeError("database went away")

    monkeypatch.setattr(routes_assets, "audit", failing_audit)
    with pytest.raises(RuntimeError):
        _direct_upload(app, app_engine, ids, stream)
    assert _files(root, "staging") == [] and _files(root, "assets") == []
    assert scalar(owner_engine, "SELECT count(*) FROM assets") == 0


def _junction(link: Path, target: Path) -> None:
    import _winapi

    target.mkdir(parents=True, exist_ok=True)
    link.parent.mkdir(parents=True, exist_ok=True)
    _winapi.CreateJunction(str(target), str(link))


@pytest.mark.skipif(os.name != "nt", reason="junctions are a Windows feature")
def test_link_inside_the_storage_tree_cannot_redirect_writes_or_reads(alice, ids, root, tmp_path, owner_engine):
    outside = tmp_path / "outside"
    tenant_dir = root / "assets" / str(ids["org_a"])
    _junction(tenant_dir, outside)
    try:
        refused = _upload(alice, ids, PNG)
        assert refused.status_code == 500 and refused.json()["error"]["code"] == "storage_path_unsafe"
        assert list(outside.iterdir()) == [] and _files(root, "staging") == []
        assert scalar(owner_engine, "SELECT count(*) FROM assets") == 0
    finally:
        os.rmdir(tenant_dir)  # removes the junction, not its target

    # A directory swapped for a link after the upload cannot be read through either.
    asset = _upload(alice, ids, PNG).json()
    moved = tmp_path / "moved"
    os.rename(tenant_dir, moved)
    _junction(tenant_dir, moved)
    try:
        download = alice.get(f"/api/v1/orgs/{ids['org_a']}/assets/{asset['id']}/content")
        assert download.status_code == 500 and download.json()["error"]["code"] == "storage_path_unsafe"
    finally:
        os.rmdir(tenant_dir)
        os.rename(moved, tenant_dir)


def test_missing_file_is_reported_not_hidden(alice, ids, root):
    asset = _upload(alice, ids, PNG).json()
    stored = root / "assets" / str(ids["org_a"]) / asset["id"]
    os.chmod(stored, stat.S_IWRITE | stat.S_IREAD)
    stored.unlink()
    download = alice.get(f"/api/v1/orgs/{ids['org_a']}/assets/{asset['id']}/content")
    assert download.status_code == 500 and download.json()["error"]["code"] == "asset_file_missing"


def test_roles_are_enforced_for_assets(alice, client_for, ids):
    asset = _upload(alice, ids, PNG).json()
    viewer = client_for("viewer@aurora.test")
    org = ids["org_a"]
    assert viewer.get(f"/api/v1/orgs/{org}/brands/{ids['brand_a']}/assets").status_code == 200
    assert viewer.get(f"/api/v1/orgs/{org}/assets/{asset['id']}/content").content == PNG
    denied = _upload(viewer, ids, PNG)
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "forbidden"
    assert _upload(client_for("editor@aurora.test"), ids, PNG).status_code == 201
    anonymous = __import__("fastapi.testclient", fromlist=["TestClient"]).TestClient(alice.http.app)
    assert anonymous.get(f"/api/v1/orgs/{org}/assets/{asset['id']}/content").status_code == 401
    assert _upload(anonymous, ids, PNG).status_code == 401


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        (b"\xff\xd8\xff\xe0\x00\x10JFIF", "image/jpeg"),
        (b"GIF89a....", "image/gif"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp"),
        (b"RIFF\x00\x00\x00\x00WAVEfmt ", "audio/wav"),
        (b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00", "video/mp4"),
        (b"\x00\x00\x00\x14ftypqt  \x00\x00\x00\x00", "video/quicktime"),
        (b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00", "image/heic"),
        (b"\x1a\x45\xdf\xa3\x01\x00\x00\x00\x00\x00\x00\x1f\x42\x82\x84webm", "video/webm"),
        (b"ID3\x04\x00\x00\x00\x00\x00\x00", "audio/mpeg"),
        (b"%PDF-1.7\n", "application/pdf"),
        ("texto con acentos: áé".encode()[:-1], "text/plain"),  # cut inside a character
        (b"\x7fELF\x02\x01\x01\x00", None),
        (b"\x00\x01\x02\x03binary", None),
        (b"\x1a\x45\xdf\xa3\x01\x00\x00matroska", None),
        (b"", None),
    ],
)
def test_media_type_detection(head, expected):
    assert detect_media_type(head) == expected


def test_file_name_cleaning():
    assert clean_filename(None) == "unnamed" and clean_filename("///") == "unnamed"
    assert clean_filename("  .hidden.  ") == "hidden"
    assert clean_filename("e\u0301.png") == "\u00e9.png"  # normalized


def test_storage_root_cannot_be_inside_the_web_application():
    with pytest.raises(ValueError, match="web application"):
        _ = Settings(storage_root=str(REPO_ROOT / "apps" / "web" / "public" / "uploads")).storage_path
    assert Settings(storage_root=".local/storage").storage_path == REPO_ROOT / ".local" / "storage"
