"""Export of database plus assets, verified restore into a new destination,
rejection of corrupt or incomplete exports, and the orphan cleanup tool."""

import hashlib
import json
import os
import shutil
import stat
import time
from pathlib import Path
from urllib.parse import quote

import pytest
from sqlalchemy import create_engine, text

from conftest import TEST_DB, submit
from test_migrations import HEAD
from glowlabs.config import REPO_ROOT
from glowlabs.db.engine import make_engine, tenant_tx
from glowlabs.storage import cleanup
from glowlabs.storage.export import ExportError, export, restore, verify_export
from glowlabs.worker.main import Worker

RESTORE_DB = "glowlabs_test_restore_export"
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4
TEXT = "Guion del Reel: café de especialidad\n".encode()

pytestmark = pytest.mark.skipif(
    not (REPO_ROOT / ".local" / "pgsql" / "bin" / "pg_dump.exe").exists() and not shutil.which("pg_dump"),
    reason="pg_dump/pg_restore not available",
)


def _upload(client, org, brand, data, name, ctype):
    response = client.post(
        f"/api/v1/orgs/{org}/brands/{brand}/assets",
        content=data, headers={"X-Filename": quote(name), "Content-Type": ctype},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _writable(path: Path) -> Path:
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    return path


def _drop(settings, database: str) -> None:
    admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)'))
    admin.dispose()


def _database_exists(settings, database: str) -> bool:
    admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        found = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": database}).scalar()
    admin.dispose()
    return bool(found)


@pytest.fixture(autouse=True)
def _clean(settings):
    root = settings.storage_path
    for area in ("assets", "staging", "quarantine"):
        for path in (root / area).rglob("*") if (root / area).exists() else []:
            if path.is_file():
                _writable(path).unlink()
    _drop(settings, RESTORE_DB)
    yield
    _drop(settings, RESTORE_DB)


@pytest.fixture
def populated(alice, bob, ids, settings, worker_engine):
    """Two tenants with goals, a budget, a finished job and assets."""
    a, b = ids["org_a"], ids["org_b"]
    assets = [
        _upload(alice, a, ids["brand_a"], PNG, "foto.png", "image/png"),
        _upload(alice, a, ids["brand_a"], TEXT, "guion.txt", "text/plain"),
        _upload(bob, b, ids["brand_b"], PNG, "photo.png", "image/png"),  # same bytes, other tenant
    ]
    goal = alice.post(f"/api/v1/orgs/{a}/brands/{ids['brand_a']}/goals", json={
        "name": "Reach", "goal_type": "awareness", "metric": "reach", "data_source": "instagram_insights",
        "unit": "count", "baseline_value": "100", "target_value": "500",
        "starts_on": "2027-01-01", "due_on": "2027-06-30"})
    assert goal.status_code == 201
    budget = alice.post(f"/api/v1/orgs/{a}/budgets", json={
        "category": "research", "period_month": "2027-01-15", "currency": "USD", "limit_amount": "20"})
    assert budget.status_code == 201
    submit(alice, a, ids["brand_a"])
    assert Worker(settings, worker_engine).run_once()
    return assets


def test_export_and_restore_roundtrip_with_verification(populated, ids, settings, tmp_path):
    out = tmp_path / "export"
    manifest = export(settings, out, TEST_DB)
    assert (manifest["format"], manifest["version"], manifest["asset_count"]) == ("glowlabs.export", 1, 3)
    assert manifest["schema_revision"] == HEAD
    assert manifest["asset_bytes"] == 2 * len(PNG) + len(TEXT)
    assert verify_export(out)["assets"] == manifest["assets"]
    assert not (tmp_path / "export.partial").exists()
    # The export carries no configuration or credentials.
    names = {p.name for p in out.rglob("*")}
    assert ".env" not in names and names >= {"manifest.json", "manifest.json.sha256", "database.dump", "assets"}
    assert settings.db_migrator_password.encode() not in (out / "manifest.json").read_bytes()

    target_storage = tmp_path / "restored-storage"
    report = restore(settings, out, RESTORE_DB, target_storage)
    assert (report["assets_verified"], report["schema_revision"]) == (3, HEAD)

    restored_owner = create_engine(settings.db_url("migrator", RESTORE_DB))
    restored_app = make_engine(settings, "app", RESTORE_DB)
    try:
        with restored_owner.connect() as conn:
            rows = conn.execute(text("SELECT id, organization_id, sha256 FROM assets ORDER BY id")).all()
            counts = {t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar()
                      for t in ("brand_goals", "budgets", "job_results", "assets", "audit_events")}
        assert counts["brand_goals"] == 1 and counts["budgets"] == 1 and counts["job_results"] == 1
        assert counts["assets"] == 3 and counts["audit_events"] >= 6
        for row in rows:  # bytes on disk match the restored database
            stored = target_storage / "assets" / str(row.organization_id) / str(row.id)
            assert hashlib.sha256(stored.read_bytes()).hexdigest() == row.sha256
            assert not os.access(stored, os.W_OK)
        # Tenant isolation survives the restore.
        with tenant_tx(restored_app, org_id=ids["org_b"]) as conn:
            assert conn.execute(text("SELECT count(*) FROM assets")).scalar() == 1
            assert conn.execute(text("SELECT count(*) FROM brand_goals")).scalar() == 0
        with restored_app.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM assets")).scalar() == 0
    finally:
        restored_owner.dispose()
        restored_app.dispose()

    # The live storage was only read: same files, same bytes.
    live = settings.storage_path / "assets"
    assert sorted(p.name for p in live.rglob("*") if p.is_file()) == sorted(a["id"] for a in populated)


def _corrupt(kind: str, out: Path, manifest: dict) -> None:
    first = out / manifest["assets"][0]["file"]
    if kind == "asset_corrupt":
        data = bytearray(first.read_bytes())
        data[20] ^= 0xFF
        first.write_bytes(bytes(data))
    elif kind == "asset_missing":
        first.unlink()
    elif kind == "unexpected_file":
        (first.parent / "00000000-0000-0000-0000-000000000000").write_bytes(b"planted")
    elif kind == "database_dump_corrupt":
        dump = out / "database.dump"
        dump.write_bytes(dump.read_bytes()[:-200])
    elif kind == "database_dump_missing":
        (out / "database.dump").unlink()
    elif kind == "manifest_corrupt":
        path = out / "manifest.json"
        path.write_text(path.read_text().replace('"asset_count": 3', '"asset_count": 2'))
    elif kind == "manifest_missing":
        (out / "manifest.json.sha256").unlink()
    elif kind == "unsupported_export":
        _rewrite_manifest(out, lambda m: m.update(version=99))
    elif kind == "manifest_invalid":
        _rewrite_manifest(out, lambda m: m["assets"][0].update(asset_id="../../../outside"))


def _rewrite_manifest(out: Path, change) -> None:
    """Tamper with the manifest and fix its checksum, like a careful attacker."""
    manifest = json.loads((out / "manifest.json").read_text())
    change(manifest)
    body = json.dumps(manifest, indent=2, sort_keys=True).encode()
    (out / "manifest.json").write_bytes(body)
    (out / "manifest.json.sha256").write_text(hashlib.sha256(body).hexdigest() + "\n")


@pytest.mark.parametrize("kind", [
    "asset_corrupt", "asset_missing", "unexpected_file", "database_dump_corrupt", "database_dump_missing",
    "manifest_corrupt", "manifest_missing", "unsupported_export", "manifest_invalid",
])
def test_corrupt_or_incomplete_exports_are_rejected_before_anything_is_created(
    populated, settings, tmp_path, kind
):
    out = tmp_path / "export"
    manifest = export(settings, out, TEST_DB)
    _corrupt(kind, out, manifest)
    with pytest.raises(ExportError) as rejected:
        verify_export(out)
    assert rejected.value.code == kind
    target_storage = tmp_path / "restored-storage"
    with pytest.raises(ExportError):
        restore(settings, out, RESTORE_DB, target_storage)
    assert not _database_exists(settings, RESTORE_DB) and not target_storage.exists()
    assert not (tmp_path / "outside").exists()


def test_restore_never_overwrites_live_data_or_existing_destinations(populated, settings, tmp_path):
    out = tmp_path / "export"
    export(settings, out, TEST_DB)
    live = settings.storage_path
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "keep.txt").write_text("someone's file")
    cases = [
        (RESTORE_DB, live, "target_is_live_storage"),
        (RESTORE_DB, live / "assets" / "inside", "target_is_live_storage"),
        (RESTORE_DB, live.parent, "target_is_live_storage"),
        (RESTORE_DB, occupied, "target_storage_not_empty"),
        (TEST_DB, tmp_path / "fresh", "target_database_exists"),
        ("postgres", tmp_path / "fresh", "target_database_exists"),
    ]
    for database, storage, code in cases:
        with pytest.raises(ExportError) as refused:
            restore(settings, out, database, storage)
        assert refused.value.code == code, (database, storage)
    assert (occupied / "keep.txt").read_text() == "someone's file"
    assert not _database_exists(settings, RESTORE_DB) and not (tmp_path / "fresh").exists()
    with pytest.raises(ExportError) as again:  # an export is never overwritten either
        export(settings, out, TEST_DB)
    assert again.value.code == "output_exists"


def test_export_fails_when_a_stored_original_was_altered(populated, ids, settings, tmp_path):
    victim = settings.storage_path / "assets" / str(ids["org_a"]) / populated[0]["id"]
    _writable(victim).write_bytes(b"\x89PNG\r\n\x1a\n" + b"tampered")
    with pytest.raises(ExportError) as failed:
        export(settings, tmp_path / "export", TEST_DB)
    assert failed.value.code == "asset_corrupt"
    assert not (tmp_path / "export").exists() and not (tmp_path / "export.partial").exists()


def test_cleanup_reports_then_quarantines_only_leftovers(populated, ids, settings):
    root = settings.storage_path
    org_dir = root / "assets" / str(ids["org_a"])
    orphan = org_dir / "11111111-1111-4111-8111-111111111111"
    recent = org_dir / "22222222-2222-4222-8222-222222222222"
    partial = root / "staging" / "abandoned.part"
    for path in (orphan, recent, partial):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"leftover")
    old = time.time() - 48 * 3600
    os.utime(orphan, (old, old))
    os.utime(partial, (old, old))
    missing = _writable(org_dir / populated[1]["id"])
    missing.unlink()

    report = cleanup.scan(settings, database=TEST_DB)  # dry run: nothing changes
    assert report["orphans"] == [str(orphan.relative_to(root))] and report["staging"] == ["abandoned.part"]
    assert report["missing"] == [f"{ids['org_a']}/{populated[1]['id']}"]
    assert orphan.exists() and partial.exists()

    cleanup.scan(settings, database=TEST_DB, apply=True)
    assert not partial.exists() and not orphan.exists()
    assert (root / "quarantine" / str(ids["org_a"]) / orphan.name).read_bytes() == b"leftover"
    assert recent.exists()  # too recent to judge: an upload may be in progress
    assert (org_dir / populated[0]["id"]).exists()  # real assets are never touched
    recent.unlink()
