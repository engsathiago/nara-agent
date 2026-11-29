"""The archive gate must bind REA observations to the frozen ZIP entries."""

from __future__ import annotations

from pathlib import Path

import pytest

from evals.rea_android_archive_gate.run_gate import run_gate


pytestmark = pytest.mark.platforms("posix")


def _rea_stub(path: Path, *, wrong_entry_hash: bool = False,
              malformed_nodes: bool = False) -> Path:
    script = """#!/usr/bin/env python3
import hashlib
import json
import pathlib
import sys
import zipfile

BAD_ENTRY = __BAD_ENTRY__
MALFORMED_NODES = __MALFORMED_NODES__
if '--version' in sys.argv:
    print('6.7.0')
else:
    target = pathlib.Path(sys.argv[2])
    target_hash = hashlib.sha256(target.read_bytes()).hexdigest()
    with zipfile.ZipFile(target) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    nodes = [{'artifact_id': 'root', 'sha256': target_hash}]
    occurrences = [{'logical_path': '.', 'artifact_id': 'root', 'hash_status': 'verified'}]
    for index, (name, content) in enumerate(entries.items()):
        digest = hashlib.sha256(content).hexdigest()
        if BAD_ENTRY and index == 0:
            digest = '0' * 64
        artifact_id = f'entry-{index}'
        nodes.append({'artifact_id': artifact_id, 'sha256': digest})
        occurrences.append({'logical_path': name, 'artifact_id': artifact_id,
                            'hash_status': 'verified'})
    if MALFORMED_NODES:
        nodes[1] = {}
    inventory = {'manifest': {'root_sha256': target_hash, 'root_format': 'apk',
                              'graph_sha256': 'f' * 64},
                 'coverage': {'status': 'complete'},
                 'integrity_contradictions': [], 'nodes': nodes,
                 'occurrences': occurrences}
    print(json.dumps({'predicate_type': 'rea.analysis', 'operation': 'inspect_artifact',
                      'subject': {'format': 'apk', 'digest': {'sha256': target_hash}},
                      'normalized_result': {'substeps': [
                          {'operation': 'inventory_artifact', 'status': 'completed',
                           'evidence': {'normalized_result': inventory}}]}}))
"""
    path.write_text(script.replace("__BAD_ENTRY__", str(wrong_entry_hash)).replace(
        "__MALFORMED_NODES__", str(malformed_nodes)), encoding="utf-8")
    path.chmod(0o755)
    return path


def test_two_rea_inventories_confirm_one_durable_mission(tmp_path: Path) -> None:
    rea = _rea_stub(tmp_path / "rea")

    result = run_gate(tmp_path / "gate", rea)

    assert result["status"] == "passed"
    assert result["route"] == "rea_android_static"
    assert result["mission_status"] == "completed"
    assert result["receipt_status"] == "confirmed"
    assert result["evidence_runs"] == 2
    assert result["entry_count"] == 2
    assert result["target_sha256_before"] == result["target_sha256_after"]
    assert len(result["artifact_ids"]) == 1  # identical canonical Evidence deduplicates


def test_wrong_entry_digest_cannot_complete_mission(tmp_path: Path) -> None:
    rea = _rea_stub(tmp_path / "rea", wrong_entry_hash=True)

    result = run_gate(tmp_path / "gate", rea)

    assert result["status"] == "blocked"
    assert "did not verify the hash" in result["reason"]
    assert "mission_status" not in result
    assert result["target_sha256_before"] == result["target_sha256_after"]


def test_malformed_rea_graph_is_reported_without_completing_mission(tmp_path: Path) -> None:
    rea = _rea_stub(tmp_path / "rea", malformed_nodes=True)

    result = run_gate(tmp_path / "gate", rea)

    assert result["status"] == "blocked"
    assert "malformed nodes" in result["reason"]
    assert (tmp_path / "gate" / "result.json").is_file()
    assert "mission_status" not in result
