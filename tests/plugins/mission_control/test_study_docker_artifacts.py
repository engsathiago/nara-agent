import io
import tarfile

import pytest

from plugins.mission_control.study_docker_artifacts import _decode_artifact


def wire(entry, payload=None):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.PAX_FORMAT) as archive:
        archive.addfile(entry, io.BytesIO(payload) if payload else None)
    return out.getvalue()


def test_bounded_regular_file():
    entry = tarfile.TarInfo("manifest.json")
    entry.size = 3
    assert _decode_artifact(wire(entry, b"123"), "manifest.json") == b"123"


@pytest.mark.parametrize("kind", [tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE, tarfile.DIRTYPE])
def test_special_artifact_rejected(kind):
    entry = tarfile.TarInfo("manifest.json")
    entry.type = kind
    with pytest.raises(ValueError):
        _decode_artifact(wire(entry), "manifest.json")


@pytest.mark.parametrize("headers", [{"path": "../outside"}, {"comment": "x" * 1024}, {"arbitrary": "metadata"}])
def test_extended_artifact_rejected(headers):
    entry = tarfile.TarInfo("manifest.json")
    entry.pax_headers = headers
    with pytest.raises(ValueError):
        _decode_artifact(wire(entry), "manifest.json")
