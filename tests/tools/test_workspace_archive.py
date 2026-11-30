"""A host-sealed outbox accepts file bytes, never tar paths or types as host instructions."""

import io
import tarfile

import pytest

from tools.delegate_workspace_contract import output_manifest
from tools.delegate_workspace_seal import archive_files


CONTRACT = {'version': 1, 'required_paths': ['report.txt'], 'allow_extra_files': True,
            'max_files': 2, 'max_total_bytes': 32, 'max_file_bytes': 20}


def _archive(rows):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w') as archive:
        root = tarfile.TarInfo('outbox')
        root.type = tarfile.DIRTYPE
        archive.addfile(root)
        for name, kind, content in rows:
            row = tarfile.TarInfo(name)
            row.type = kind
            row.linkname = '/etc/passwd' if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE) else ''
            row.size = len(content) if kind == tarfile.REGTYPE else 0
            archive.addfile(row, io.BytesIO(content) if kind == tarfile.REGTYPE else None)
    return stream.getvalue()


@pytest.mark.parametrize('rows', [
    [('outbox/../escape', tarfile.REGTYPE, b'x')],
    [('/outbox/absolute', tarfile.REGTYPE, b'x')],
    [('outbox/link', tarfile.SYMTYPE, b'')],
    [('outbox/link', tarfile.LNKTYPE, b'')],
    [('outbox/device', tarfile.CHRTYPE, b'')],
    [('outbox/pipe', tarfile.FIFOTYPE, b'')],
    [('outbox/large', tarfile.REGTYPE, b'x' * 21)],
    [('outbox/a', tarfile.REGTYPE, b'x' * 20), ('outbox/b', tarfile.REGTYPE, b'x' * 20)],
    [('outbox/a', tarfile.REGTYPE, b'x'), ('outbox/a', tarfile.REGTYPE, b'x')],
    [('outbox/a', tarfile.REGTYPE, b'x'), ('./outbox/a', tarfile.REGTYPE, b'x')],
    [('outbox/a', tarfile.REGTYPE, b'x'), ('outbox/a/b', tarfile.REGTYPE, b'x')],
])
def test_untrusted_archive_is_rejected_before_any_artifact_delivery(rows):
    with pytest.raises(ValueError):
        archive_files(_archive(rows), CONTRACT)


def test_exact_bytes_survive_sealing_and_missing_output_is_partial():
    rows = archive_files(_archive([('outbox/report.txt', tarfile.REGTYPE, b'hello\x00world')]), CONTRACT)
    prepared = {'output_contract': CONTRACT, 'input_manifest_sha256': '0' * 64}
    complete = output_manifest(rows, prepared, True)
    assert complete['status'] == 'completed' and complete['files'][0]['size_bytes'] == 11
    assert complete['files'][0]['content_base64'] == 'aGVsbG8Ad29ybGQ='
    assert output_manifest(rows, prepared, False)['status'] == 'partial'
    assert output_manifest([], prepared, True)['status'] == 'partial'
