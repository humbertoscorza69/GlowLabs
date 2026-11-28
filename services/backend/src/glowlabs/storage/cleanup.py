"""Find what interrupted uploads left behind in the storage root.

    python -m glowlabs.storage.cleanup [--apply] [--min-age-hours 24]

Without ``--apply`` it only reports. Three kinds of leftovers:

* staging files: partial uploads that were never finalized. Never visible as
  assets. With ``--apply`` they are deleted.
* orphan files: finalized files with no database row (the request failed
  between storing the file and committing the row). Never visible as assets.
  With ``--apply`` they are moved to ``quarantine/``, not deleted.
* missing files: asset rows whose file is gone. Reported only; this tool never
  changes the database.

Only files older than ``--min-age-hours`` are touched, so an upload in
progress is never mistaken for a leftover. Assets that have a row are never
moved or deleted.
"""

from __future__ import annotations

import argparse
import os
import stat
import time
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import create_engine, text

from glowlabs.config import Settings, get_settings
from glowlabs.storage.local import is_reparse_point


def _is_uuid(value: str) -> bool:
    try:
        return str(UUID(value)) == value
    except ValueError:
        return False


def scan(settings: Settings, *, min_age_hours: float = 24, apply: bool = False,
         database: str | None = None) -> dict[str, Any]:
    root = settings.storage_path
    cutoff = time.time() - min_age_hours * 3600
    engine = create_engine(settings.db_url("migrator", database))
    try:
        with engine.connect() as conn:
            known = {(str(r.organization_id), str(r.id))
                     for r in conn.execute(text("SELECT organization_id, id FROM assets"))}
    finally:
        engine.dispose()

    report: dict[str, Any] = {"staging": [], "orphans": [], "missing": [], "skipped": [], "applied": apply}

    staging = root / "staging"
    if staging.is_dir() and not is_reparse_point(staging):
        for path in sorted(staging.iterdir()):
            if path.is_file() and path.stat().st_mtime < cutoff:
                report["staging"].append(path.name)
                if apply:
                    path.unlink()

    on_disk: set[tuple[str, str]] = set()
    assets = root / "assets"
    if assets.is_dir() and not is_reparse_point(assets):
        for org_dir in sorted(assets.iterdir()):
            if is_reparse_point(org_dir) or not org_dir.is_dir() or not _is_uuid(org_dir.name):
                report["skipped"].append(str(org_dir.relative_to(root)))
                continue
            for path in sorted(org_dir.iterdir()):
                relative = str(path.relative_to(root))
                if is_reparse_point(path) or not path.is_file() or not _is_uuid(path.name):
                    report["skipped"].append(relative)
                    continue
                key = (org_dir.name, path.name)
                on_disk.add(key)
                if key in known or path.stat().st_mtime >= cutoff:
                    continue
                report["orphans"].append(relative)
                if apply:
                    target = root / "quarantine" / org_dir.name / path.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if not os.path.lexists(target):
                        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
                        os.rename(path, target)

    report["missing"] = sorted(f"{org}/{asset}" for org, asset in known - on_disk)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="delete staging leftovers and quarantine orphans")
    parser.add_argument("--min-age-hours", type=float, default=24)
    args = parser.parse_args()
    report = scan(get_settings(), min_age_hours=args.min_age_hours, apply=args.apply)
    verb = ("deleted", "moved to quarantine") if args.apply else ("would delete", "would quarantine")
    print(f"Staging leftovers ({verb[0]}): {len(report['staging'])}")
    print(f"Files without a database row ({verb[1]}): {len(report['orphans'])}")
    print(f"Asset rows whose file is missing (reported only): {len(report['missing'])}")
    for name in report["missing"]:
        print(f"  missing: {name}")
    if report["skipped"]:
        print(f"Unexpected entries left untouched: {len(report['skipped'])}")
    if report["missing"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
