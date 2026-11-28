"""Versioned export of the database plus asset files, and verified restore.

    python -m glowlabs.storage.export export  --out DIR [--database NAME]
    python -m glowlabs.storage.export verify  --export DIR
    python -m glowlabs.storage.export restore --export DIR --target-database NAME --target-storage DIR

An export directory holds::

    manifest.json           format, version, schema revision, checksums of everything below
    manifest.json.sha256    checksum of the manifest itself
    database.dump           pg_dump custom format (schema, data, policies, grants)
    assets/<org>/<asset>    every asset file referenced by the database

The asset list and the dump come from one database snapshot, so they agree
with each other even if uploads happen during the export. It contains no role
passwords and nothing from ``.env``.

Restore never touches live data: it requires a database that does not exist
and a storage directory that does not exist or is empty, and it refuses the
application's own storage root. Everything in the export is verified against
the manifest before anything is created; after restoring, every asset row in
the new database is checked against the restored files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import create_engine, text

from glowlabs.config import REPO_ROOT, Settings, get_settings
from glowlabs.db.provision import provision
from glowlabs.storage.local import CHUNK_BYTES, LocalAssetStore, StorageError

FORMAT = "glowlabs.export"
VERSION = 1
MANIFEST = "manifest.json"
DUMP = "database.dump"


class ExportError(Exception):
    """``code`` is a stable identifier; the message says what and where."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


def pg_tool(name: str) -> str:
    local = REPO_ROOT / ".local" / "pgsql" / "bin" / f"{name}.exe"
    found = str(local) if local.exists() else shutil.which(name)
    if not found:
        raise ExportError("pg_tool_missing", f"{name} not found (run scripts\\get-postgres.ps1)")
    return found


def file_digest(path: Path) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    with open(path, "rb") as handle:
        while chunk := handle.read(CHUNK_BYTES):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _pg_env(settings: Settings) -> dict[str, str]:
    return {**os.environ, "PGPASSWORD": settings.db_migrator_password}


def _pg_args(settings: Settings) -> list[str]:
    return ["-h", settings.db_host, "-p", str(settings.db_port), "-U", "glowlabs_migrator"]


def _asset_file(base: Path, org_id: str, asset_id: str) -> Path:
    # Built from validated UUIDs, never from a path written in the manifest.
    return base / "assets" / str(UUID(org_id)) / str(UUID(asset_id))


# --- export ------------------------------------------------------------------


def export(settings: Settings, out_dir: Path, database: str | None = None) -> dict[str, Any]:
    database = database or settings.db_name
    out_dir = Path(os.path.abspath(out_dir))
    if out_dir.exists():
        raise ExportError("output_exists", f"{out_dir} already exists; exports are never overwritten")
    work = out_dir.with_name(out_dir.name + ".partial")
    if work.exists():
        raise ExportError("output_exists", f"{work} is left over from an interrupted export; remove it")
    store = LocalAssetStore(settings.storage_path)
    pg_dump = pg_tool("pg_dump")
    work.mkdir(parents=True)
    try:
        manifest = _write_export(settings, store, pg_dump, work, database)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)  # our own unfinished directory
        raise
    os.rename(work, out_dir)  # only a complete export gets the final name
    return manifest


def _write_export(
    settings: Settings, store: LocalAssetStore, pg_dump: str, work: Path, database: str
) -> dict[str, Any]:
    engine = create_engine(settings.db_url("migrator", database), isolation_level="REPEATABLE READ")
    try:
        with engine.connect() as conn:
            # One snapshot for the asset list and the dump.
            snapshot = conn.execute(text("SELECT pg_export_snapshot()")).scalar_one()
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            rows = conn.execute(text(
                "SELECT id, organization_id, sha256, size_bytes FROM assets ORDER BY organization_id, id"
            )).all()
            subprocess.run(
                [pg_dump, *_pg_args(settings), "-Fc", f"--snapshot={snapshot}", "-f", str(work / DUMP), database],
                check=True, env=_pg_env(settings),
            )
    finally:
        engine.dispose()

    assets = []
    for row in rows:
        org_id, asset_id = str(row.organization_id), str(row.id)
        target = _asset_file(work, org_id, asset_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with store.open(row.organization_id, row.id) as source, open(target, "xb") as copy:
                shutil.copyfileobj(source, copy, CHUNK_BYTES)
        except StorageError as exc:
            raise ExportError(exc.code, f"asset {asset_id} cannot be read from storage") from exc
        sha, size = file_digest(target)
        if (sha, size) != (row.sha256, row.size_bytes):
            raise ExportError("asset_corrupt", f"stored file of asset {asset_id} does not match its checksum")
        assets.append({"asset_id": asset_id, "organization_id": org_id,
                       "file": f"assets/{org_id}/{asset_id}", "sha256": sha, "bytes": size})

    dump_sha, dump_size = file_digest(work / DUMP)
    manifest = {
        "format": FORMAT,
        "version": VERSION,
        "created_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_database": database,
        "schema_revision": revision,
        "database": {"file": DUMP, "sha256": dump_sha, "bytes": dump_size,
                     "format": "pg_dump custom (-Fc)"},
        "asset_count": len(assets),
        "asset_bytes": sum(a["bytes"] for a in assets),
        "assets": assets,
    }
    body = json.dumps(manifest, indent=2, sort_keys=True).encode()
    (work / MANIFEST).write_bytes(body)
    (work / f"{MANIFEST}.sha256").write_text(hashlib.sha256(body).hexdigest() + "\n", encoding="ascii")
    return manifest


# --- verify ------------------------------------------------------------------


def verify_export(export_dir: Path) -> dict[str, Any]:
    """Check an export against its manifest. Raises ``ExportError``."""
    export_dir = Path(os.path.abspath(export_dir))
    manifest_path = export_dir / MANIFEST
    checksum_path = export_dir / f"{MANIFEST}.sha256"
    if not manifest_path.is_file() or not checksum_path.is_file():
        raise ExportError("manifest_missing", "manifest.json or its checksum is missing (incomplete export)")
    body = manifest_path.read_bytes()
    if hashlib.sha256(body).hexdigest() != checksum_path.read_text(encoding="ascii").strip():
        raise ExportError("manifest_corrupt", "manifest.json does not match its checksum")
    try:
        manifest = json.loads(body)
        if manifest["format"] != FORMAT or manifest["version"] != VERSION:
            raise ExportError("unsupported_export", f"expected {FORMAT} version {VERSION}")
        dump, assets = manifest["database"], manifest["assets"]
        expected = {(a["organization_id"], a["asset_id"]): (a["sha256"], a["bytes"]) for a in assets}
        files = {key: _asset_file(export_dir, *key) for key in expected}
    except (KeyError, TypeError, ValueError) as exc:
        raise ExportError("manifest_invalid", "manifest.json is not a valid export manifest") from exc
    if len(expected) != len(assets) or manifest.get("asset_count") != len(assets):
        raise ExportError("manifest_invalid", "asset list is inconsistent")

    dump_path = export_dir / DUMP
    if not dump_path.is_file():
        raise ExportError("database_dump_missing", "database.dump is missing")
    if file_digest(dump_path) != (dump["sha256"], dump["bytes"]):
        raise ExportError("database_dump_corrupt", "database.dump does not match the manifest")

    for key, path in files.items():
        if not path.is_file() or path.is_symlink():
            raise ExportError("asset_missing", f"asset file {key[1]} is missing")
        if file_digest(path) != expected[key]:
            raise ExportError("asset_corrupt", f"asset file {key[1]} does not match the manifest")
    assets_dir = export_dir / "assets"
    on_disk = {p for p in assets_dir.rglob("*") if p.is_file()} if assets_dir.exists() else set()
    unexpected = on_disk - set(files.values())
    if unexpected:
        raise ExportError("unexpected_file", f"{len(unexpected)} file(s) are not listed in the manifest")
    return manifest


# --- restore -----------------------------------------------------------------


def _inside(path: Path, other: Path) -> bool:
    path, other = path.resolve(), other.resolve()
    return path == other or other in path.parents


def restore(
    settings: Settings, export_dir: Path, target_database: str, target_storage: Path
) -> dict[str, Any]:
    """Restore into a NEW database and a NEW storage directory, then verify
    that every asset row has its file with the recorded checksum."""
    manifest = verify_export(export_dir)  # nothing is created unless this passes
    export_dir = Path(os.path.abspath(export_dir))
    target_storage = Path(os.path.abspath(target_storage))
    live = settings.storage_path
    if _inside(target_storage, live) or _inside(live, target_storage):
        raise ExportError("target_is_live_storage", "the target storage overlaps the application's storage root")
    if target_storage.exists() and any(target_storage.iterdir()):
        raise ExportError("target_storage_not_empty", f"{target_storage} is not empty; restores never overwrite")
    if target_database == settings.db_name:
        raise ExportError("target_database_exists", "the target is the application database")
    admin = create_engine(settings.db_url("admin", "postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": target_database}
            ).scalar()
    finally:
        admin.dispose()
    if exists:
        raise ExportError("target_database_exists", f"database '{target_database}' already exists")
    pg_restore = pg_tool("pg_restore")

    provision(settings, target_database)
    subprocess.run(
        [pg_restore, *_pg_args(settings), "-d", target_database, "--exit-on-error",
         "--single-transaction", str(export_dir / DUMP)],
        check=True, env=_pg_env(settings),
    )
    for item in manifest["assets"]:
        source = _asset_file(export_dir, item["organization_id"], item["asset_id"])
        target = _asset_file(target_storage, item["organization_id"], item["asset_id"])
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(source, "rb") as src, open(target, "xb") as dst:
            shutil.copyfileobj(src, dst, CHUNK_BYTES)
        os.chmod(target, stat.S_IREAD)
    return verify_restore(settings, target_database, target_storage, manifest)


def verify_restore(
    settings: Settings, database: str, storage: Path, manifest: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Every asset row of ``database`` must have its file in ``storage`` with
    the recorded size and checksum, and no file may lack a row."""
    engine = create_engine(settings.db_url("migrator", database))
    try:
        with engine.connect() as conn:
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            rows = conn.execute(text("SELECT id, organization_id, sha256, size_bytes FROM assets")).all()
    finally:
        engine.dispose()
    store = LocalAssetStore(storage)
    referenced = set()
    for row in rows:
        path = _asset_file(Path(storage), str(row.organization_id), str(row.id))
        referenced.add(path)
        try:
            actual = store.checksum(row.organization_id, row.id)
        except StorageError as exc:
            raise ExportError("restored_asset_missing", f"asset {row.id} has no file after restore") from exc
        if actual != (row.sha256, row.size_bytes):
            raise ExportError("restored_asset_corrupt", f"asset {row.id} does not match its database checksum")
    assets_dir = Path(storage) / "assets"
    on_disk = {p for p in assets_dir.rglob("*") if p.is_file()} if assets_dir.exists() else set()
    if on_disk - referenced:
        raise ExportError("restored_file_without_row", "restored files exist that the database does not reference")
    if manifest is not None:
        if len(rows) != manifest["asset_count"]:
            raise ExportError("restored_count_mismatch", "the database and the manifest disagree on the assets")
        if revision != manifest["schema_revision"]:
            raise ExportError("restored_revision_mismatch", "schema revision differs from the manifest")
    return {"database": database, "storage": str(storage), "schema_revision": revision,
            "assets_verified": len(rows), "asset_bytes": sum(r.size_bytes for r in rows)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("export")
    cmd.add_argument("--out", required=True, type=Path)
    cmd.add_argument("--database", default=None)
    cmd = commands.add_parser("verify")
    cmd.add_argument("--export", required=True, type=Path, dest="export_dir")
    cmd = commands.add_parser("restore")
    cmd.add_argument("--export", required=True, type=Path, dest="export_dir")
    cmd.add_argument("--target-database", required=True)
    cmd.add_argument("--target-storage", required=True, type=Path)
    args = parser.parse_args()
    settings = get_settings()
    try:
        if args.command == "export":
            manifest = export(settings, args.out, args.database)
            print(f"Export written: {args.out}")
            print(f"Schema revision {manifest['schema_revision']}, {manifest['asset_count']} asset(s), "
                  f"{manifest['asset_bytes']} bytes of assets.")
        elif args.command == "verify":
            manifest = verify_export(args.export_dir)
            print(f"Export is complete and intact: schema revision {manifest['schema_revision']}, "
                  f"{manifest['asset_count']} asset(s).")
        else:
            report = restore(settings, args.export_dir, args.target_database, args.target_storage)
            print(f"Restored into database '{report['database']}' and storage {report['storage']}.")
            print(f"Verified {report['assets_verified']} asset(s) against the restored database "
                  f"(schema revision {report['schema_revision']}).")
    except ExportError as exc:
        print(f"FAILED - {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
