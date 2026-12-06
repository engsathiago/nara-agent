"""Read-only destination observations for effects with a durable, exact intent."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

from plugins.mission_control.contracts import Receipt


LOCAL_FILE_RECOVERY_METHOD = "supervisor local file SHA-256 observation"


def _open_without_symlinks(path: Path) -> int:
    """Open every directory relative to a pinned parent descriptor."""
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(path.anchor, directory_flags)
    try:
        for component in path.parts[1:-1]:
            if component == "..":
                raise ValueError("parent traversal is unavailable for file verification")
            child = os.open(component, directory_flags, dir_fd=parent)
            os.close(parent)
            parent = child
        return os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    finally:
        os.close(parent)


def observe_local_file_sha256(path: str, *, no_symlink_components: bool = False) -> str | None:
    """Read the digest of a stable regular file without following the final symlink."""
    if not Path(path).is_absolute() or not hasattr(os, "O_NOFOLLOW"):
        return None
    try:
        if no_symlink_components:
            if not hasattr(os, "O_DIRECTORY"):
                return None
            fd = _open_without_symlinks(Path(path))
        else:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            before = os.fstat(source.fileno())
            if not stat.S_ISREG(before.st_mode):
                return None
            actual = hashlib.file_digest(source, "sha256").hexdigest()
            after = os.fstat(source.fileno())
    except (NotImplementedError, OSError, ValueError):
        return None
    identity = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns, item.st_ctime_ns)
    if identity(before) != identity(after):
        return None
    return actual


def observe_local_file_write(receipt: Receipt, *, no_symlink_components: bool = False) -> dict[str, str] | None:
    """Confirm the intended final bytes without repeating a lost file write.

    A missing or different file is inconclusive: the write could have happened
    and another actor could have changed the destination afterwards.
    """
    expected = receipt.expected_effect
    if expected.get("kind") != "local_file_sha256_v1":
        return None
    path = expected.get("path")
    digest = expected.get("sha256")
    if (receipt.tool != "write_file" or not isinstance(path, str)
            or not isinstance(digest, str) or len(digest) != 64):
        return None
    actual = observe_local_file_sha256(path, no_symlink_components=no_symlink_components)
    if actual != digest:
        return None
    return {"observation": "destination bytes match prepared write intent",
            "evidence_reference": f"sha256:{actual}", "path": path}
