"""Local asset store: immutable originals on disk, addressed only by IDs.

Layout under the storage root::

    assets/<organization_id>/<asset_id>     finalized originals (read-only)
    staging/<random>.part                   uploads in progress
    quarantine/...                          orphans set aside by the cleanup tool

Paths are built exclusively from UUIDs that this code generated or read from
the database. A client-supplied file name is metadata and never reaches the
filesystem. Before a file is created or opened, every directory between the
root and the file is checked: a symbolic link, junction or any other reparse
point is refused, and the resolved path must still be inside the root.

Upload flow: stream into ``staging`` (bounded memory, size limit, checksum),
then ``finalize`` moves the file to its final name, which fails if the name is
taken, and makes it read-only. The database row is inserted after that; a file
without a row is an orphan handled by ``glowlabs.storage.cleanup``.
"""

from __future__ import annotations

import hashlib
import os
import stat
import uuid
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

HEAD_BYTES = 8192
CHUNK_BYTES = 1024 * 1024


class StorageError(Exception):
    code = "storage_error"


class UnsafePath(StorageError):
    """A directory in the storage tree is a link, or the path leaves the root."""

    code = "storage_path_unsafe"


class TooLarge(StorageError):
    code = "upload_too_large"


class AssetFileMissing(StorageError):
    code = "asset_file_missing"


def is_reparse_point(path: Path) -> bool:
    """True for symbolic links, junctions and other Windows reparse points."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return True
    attributes = getattr(info, "st_file_attributes", 0)
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


class StagedUpload:
    """One upload being written. Tracks size, checksum and the first bytes."""

    def __init__(self, path: Path, max_bytes: int) -> None:
        self.path = path
        self.max_bytes = max_bytes
        self.size = 0
        self.head = b""
        self._hash = hashlib.sha256()
        self._file: BinaryIO | None = open(path, "xb")  # noqa: SIM115 - closed in close()

    def write(self, chunk: bytes) -> None:
        if self._file is None:
            raise StorageError("upload already closed")
        self.size += len(chunk)
        if self.size > self.max_bytes:
            raise TooLarge()
        if len(self.head) < HEAD_BYTES:
            self.head += chunk[: HEAD_BYTES - len(self.head)]
        self._hash.update(chunk)
        self._file.write(chunk)

    def close(self) -> None:
        if self._file is not None:
            self._file.flush()
            os.fsync(self._file.fileno())
            self._file.close()
            self._file = None

    @property
    def sha256(self) -> str:
        return self._hash.hexdigest()

    def discard(self) -> None:
        """Remove the partial file. Safe to call more than once."""
        if self._file is not None:
            self._file.close()
            self._file = None
        self.path.unlink(missing_ok=True)


class LocalAssetStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(os.path.abspath(root))

    # -- paths ---------------------------------------------------------------

    def _checked_dir(self, *parts: str, create: bool) -> Path:
        """Directory ``root/parts...`` with every level verified."""
        if create:
            self.root.mkdir(parents=True, exist_ok=True)
        real_root = self.root.resolve()
        current = self.root
        for part in parts:
            current = current / part
            if is_reparse_point(current):
                raise UnsafePath(f"refusing to follow a link in the storage tree: {part}")
            if create:
                current.mkdir(exist_ok=True)
        resolved = current.resolve()
        if resolved != real_root and real_root not in resolved.parents:
            raise UnsafePath("path leaves the storage root")
        return current

    def asset_path(self, org_id: UUID, asset_id: UUID, *, create_parents: bool = False) -> Path:
        # str(UUID(...)) is canonical hex and dashes: nothing a path can abuse.
        directory = self._checked_dir("assets", str(UUID(str(org_id))), create=create_parents)
        return directory / str(UUID(str(asset_id)))

    # -- upload --------------------------------------------------------------

    def stage(self, max_bytes: int) -> StagedUpload:
        directory = self._checked_dir("staging", create=True)
        return StagedUpload(directory / f"{uuid.uuid4().hex}.part", max_bytes)

    def finalize(self, staged: StagedUpload, org_id: UUID, asset_id: UUID) -> Path:
        """Move a completed upload to its final, immutable location."""
        staged.close()
        target = self.asset_path(org_id, asset_id, create_parents=True)
        if os.path.lexists(target):
            raise StorageError("an asset file with this id already exists")
        os.rename(staged.path, target)  # same volume; never replaces an existing file
        os.chmod(target, stat.S_IREAD)
        return target

    def remove_uncommitted(self, org_id: UUID, asset_id: UUID) -> None:
        """Undo ``finalize`` for an upload whose database row was not written."""
        try:
            target = self.asset_path(org_id, asset_id)
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            target.unlink()
        except (OSError, StorageError):
            pass  # left for the cleanup tool

    # -- read ----------------------------------------------------------------

    def open(self, org_id: UUID, asset_id: UUID) -> BinaryIO:
        path = self.asset_path(org_id, asset_id)
        if is_reparse_point(path):
            raise UnsafePath("asset file is a link")
        try:
            info = os.lstat(path)
        except FileNotFoundError as exc:
            raise AssetFileMissing() from exc
        if not stat.S_ISREG(info.st_mode):
            raise UnsafePath("asset path is not a regular file")
        return open(path, "rb")  # noqa: SIM115 - the caller streams and closes it

    def checksum(self, org_id: UUID, asset_id: UUID) -> tuple[str, int]:
        digest, size = hashlib.sha256(), 0
        with self.open(org_id, asset_id) as handle:
            while chunk := handle.read(CHUNK_BYTES):
                digest.update(chunk)
                size += len(chunk)
        return digest.hexdigest(), size
