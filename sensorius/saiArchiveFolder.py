"""Validate and publish weekly copies to a host-managed synced folder.

Staging and checksum verification keep partially copied files out of the
published archive names observed by cloud storage applications.
"""

from collections.abc import Callable
import ctypes
import errno
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile

FOLDER_ERROR = "Choose an existing absolute synced folder path outside the local archive directory."


def resolve_folder(value: str, archive_root: Path) -> Path:
    """Resolve an existing destination outside the managed archive tree."""
    path = Path(value)
    if not path.is_absolute() or any(not character.isprintable() for character in value):
        raise ValueError(FOLDER_ERROR)
    try:
        path = path.resolve(strict=True)
        if path.is_dir() and not path.is_relative_to(archive_root.resolve()):
            return path
    except (OSError, RuntimeError, ValueError):
        pass
    raise ValueError(FOLDER_ERROR)


def file_digest(path: Path) -> str:
    """Return the SHA-256 digest without loading the entire file into memory."""
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


class FolderCopyConflict(FileExistsError):
    """A synced folder already contains a different file under the archive name."""


def _publish_new_file(source: Path, destination: Path) -> None:
    if os.name == "nt":
        source.rename(destination)
        return
    if sys.platform == "darwin":
        # An exclusive rename also works on macOS volumes without hard links.
        rename_exclusive = ctypes.CDLL(None, use_errno=True).renamex_np
        rename_exclusive.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        rename_exclusive.restype = ctypes.c_int
        if rename_exclusive(os.fsencode(source), os.fsencode(destination), 0x00000004) == 0:
            return
        error = ctypes.get_errno()
        if error not in {errno.ENOTSUP, errno.EINVAL}:
            raise OSError(error, os.strerror(error), destination)
    os.link(source, destination)


def copy_to_folder(
    snapshot: Path, destination: Path, digest: str, prior_digest: str | None, configured: Callable[[], bool],
) -> bool:
    """Verify and publish a copy, preserving any unrelated file at the destination."""
    if destination.is_symlink() or (destination.exists() and not destination.is_file()):
        raise FolderCopyConflict(destination)
    existing_digest = file_digest(destination) if destination.is_file() else None
    if existing_digest == digest:
        return False
    if existing_digest is not None and existing_digest != prior_digest:
        raise FolderCopyConflict(destination)

    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=destination.parent, prefix=".sensorius-", suffix=".part", delete=False,
        ) as stage:
            temporary = Path(stage.name)
            with snapshot.open("rb") as source:
                shutil.copyfileobj(source, stage)
            stage.flush()
            os.fsync(stage.fileno())
        if file_digest(temporary) != digest:
            raise OSError("Synced folder copy did not match the weekly archive")
        if not configured():
            return False
        if existing_digest is not None:
            if destination.is_symlink() or not destination.is_file() or file_digest(destination) != existing_digest:
                raise FolderCopyConflict(destination)
            temporary.replace(destination)
        else:
            try:
                _publish_new_file(temporary, destination)
            except FileExistsError as exc:
                raise FolderCopyConflict(destination) from exc
        return True
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
