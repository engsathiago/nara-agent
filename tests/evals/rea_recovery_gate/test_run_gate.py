"""A crashed REA worker must reconcile known Evidence and hold unknown effects."""

from __future__ import annotations

from pathlib import Path

import pytest

from evals.rea_recovery_gate.run_gate import run_gate


pytestmark = pytest.mark.platforms("posix")


def _rea_stub(path: Path, *, wrong_hash: bool = False) -> Path:
    digest_assignment = '"0" * 64' if wrong_hash else "digest"
    path.write_text(
        "#!/usr/bin/env python3\n"
        "import hashlib, json, pathlib, sys\n"
        "if '--version' in sys.argv:\n"
        "    print('6.7.0')\n"
        "elif 'capture-process' in sys.argv:\n"
        "    scenario = json.loads(pathlib.Path(sys.argv[2]).read_text())\n"
        "    digest = hashlib.sha256(pathlib.Path(scenario['executable']).read_bytes()).hexdigest()\n"
        "    digest = " + digest_assignment + "\n"
        "    print(json.dumps({'evidence_id': 'ev_owned_fixture',\n"
        "        'predicate_type': 'rea.process-capture',\n"
        "        'operation': 'capture_process_scenario',\n"
        "        'normalized_result': {\n"
        "            'manifest': {'selected_executable_sha256': digest},\n"
        "            'exit': {'code': 0}, 'truncated': False,\n"
        "            'frames': [{'data': 'nara-fixture:38\\r\\n'}]}}))\n"
        "elif 'compare-process-captures' in sys.argv:\n"
        "    print(json.dumps({'predicate_type': 'rea.process-comparison',\n"
        "        'normalized_result': {\n"
        "            'terminal': 'unchanged', 'interaction': 'unchanged',\n"
        "            'exit': 'unchanged', 'filesystem': 'unchanged',\n"
        "            'process': 'unknown'}}))\n",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


def test_crash_reconciles_known_and_holds_unknown_without_second_capture(tmp_path: Path) -> None:
    rea = _rea_stub(tmp_path / "rea")

    result = run_gate(tmp_path / "gate", rea)

    assert result["status"] == "passed"
    assert result["known"]["mission_status"] == "completed"
    assert result["known"]["receipt_status"] == "confirmed"
    assert result["known"]["artifact_id"].startswith("sha256:")
    assert result["unknown"]["status"] == "reconcile_required"
    assert result["unknown"]["mission_status"] == "needs_input"
    assert result["unknown"]["receipt_status"] == "unknown"
    for case in (result["known"], result["unknown"]):
        assert case["capture_attempts"] == 1
        assert case["event_count"] == case["event_count_after_retry"]


def test_unbound_rea_evidence_never_confirms_receipt(tmp_path: Path) -> None:
    rea = _rea_stub(tmp_path / "rea", wrong_hash=True)

    result = run_gate(tmp_path / "gate", rea)

    assert result["status"] == "failed"
    assert result["known"]["status"] == "reconcile_required"
    assert result["known"]["receipt_status"] == "unknown"
    assert result["known"]["mission_status"] == "needs_input"
    assert result["known"]["capture_attempts"] == 1
