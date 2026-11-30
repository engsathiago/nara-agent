"""Bounded transfers between the trusted evaluator and its private Docker workspace."""

import io
import os
import selectors
import subprocess
import tarfile
import tempfile
import time


def send_source(executable, container, source):
    if len(source) > 65536:
        raise ValueError("ZIP fixture exceeds the transfer limit")
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        entry = tarfile.TarInfo("source.zip")
        entry.size = len(source)
        archive.addfile(entry, io.BytesIO(source))
    subprocess.run([executable, "exec", "-i", container, "tar", "xf", "-", "-C", "/opt/nara-eval"],
                   input=stream.getvalue(), capture_output=True, timeout=8, check=True)


def read_artifact(executable, container, name):
    """Return exact bytes or None for a missing file. Never execute container binaries."""
    if name not in {"manifest.json", "source.zip"}:
        raise ValueError("unknown evaluator artifact")
    deadline = time.monotonic() + 8
    limit = 131072
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
        [executable, "cp", f"{container}:/opt/nara-eval/{name}", "-"],
        stdout=subprocess.PIPE, stderr=errors,
    ) as proc:
        try:
            data = bytearray()
            with selectors.DefaultSelector() as ready:
                ready.register(proc.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not ready.select(remaining):
                        raise TimeoutError("artifact transfer timed out")
                    chunk = os.read(proc.stdout.fileno(), min(32768, limit + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ValueError("artifact exceeds transfer limit")
            status = proc.wait(timeout=max(0.01, deadline - time.monotonic()))
            if status:
                errors.seek(0)
                if b"Could not find the file" in errors.read(4096):
                    return None
                raise RuntimeError("Docker artifact transport failed")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    return _decode_artifact(data, name)


def _decode_artifact(data, name):
    # Docker may emit one POSIX timestamp header. Check its size before the tar
    # decoder reads or interprets it, and reject path/link/sparse redefinitions.
    header = tarfile.TarInfo.frombuf(bytes(data[:512]), "utf-8", "strict")
    if header.type == tarfile.XHDTYPE:
        if not 0 < header.size <= 512:
            raise ValueError("invalid extended artifact header size")
        header = tarfile.TarInfo.frombuf(bytes(data[1024:1536]), "utf-8", "strict")
    if header.type not in {tarfile.REGTYPE, tarfile.AREGTYPE} or header.name != name or header.size > 65536:
        raise ValueError("invalid evaluator artifact header")
    start = 1536 if data[156:157] == tarfile.XHDTYPE else 512
    end = start + (header.size + 511) // 512 * 512
    if len(data) < end + 1024 or any(data[end:]):
        raise ValueError("invalid trailing artifact framing")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        entry = archive.next()
        if not entry or entry.name != name or entry.type not in {tarfile.REGTYPE, tarfile.AREGTYPE} or entry.size > 65536:
            raise ValueError("invalid evaluator artifact type, name or size")
        if set(entry.pax_headers) - {"atime", "ctime", "mtime"}:
            raise ValueError("unexpected extended artifact header")
        result = archive.extractfile(entry).read(65537)
        if len(result) != entry.size or archive.next() is not None:
            raise ValueError("invalid evaluator artifact framing")
        return result
