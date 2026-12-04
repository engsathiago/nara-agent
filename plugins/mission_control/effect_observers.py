"""Read-only destination observations for effects with a durable, exact intent."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

from plugins.mission_control.contracts import Receipt


def observe_local_file_write(receipt: Receipt) -> dict[str, str] | None:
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
            or not Path(path).is_absolute() or not isinstance(digest, str)
            or len(digest) != 64 or not hasattr(os, "O_NOFOLLOW")):
        return None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as source:
            before = os.fstat(source.fileno())
            if not stat.S_ISREG(before.st_mode):
                return None
            actual = hashlib.file_digest(source, "sha256").hexdigest()
            after = os.fstat(source.fileno())
    except (OSError, ValueError):
        return None
    identity = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns, item.st_ctime_ns)
    if identity(before) != identity(after) or actual != digest:
        return None
    return {"observation": "destination bytes match prepared write intent",
            "evidence_reference": f"sha256:{actual}", "path": path}
