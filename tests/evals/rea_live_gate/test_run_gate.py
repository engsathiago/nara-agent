"""B2 gate must preserve owned evidence and refuse unverified REA captures."""

from __future__ import annotations

import json
from pathlib import Path

from evals.rea_live_gate.run_gate import _sha256, run_gate


def _rea_stub(path: Path, capture_response: dict, *, exit_code: int) -> Path:
    path.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        "if '--version' in sys.argv:\n"
        "    print('6.7.0')\n"
        "else:\n"
        f"    print(json.dumps({capture_response!r}))\n"
        f"    raise SystemExit({exit_code})\n",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


def test_gate_keeps_binary_and_reports_unavailable_capture(tmp_path: Path) -> None:
    rea = _rea_stub(
        tmp_path / "rea",
        {"code": "capability_unavailable", "category": "unsupported_provider",
         "message": "process helper unavailable"},
        exit_code=1,
    )

    result = run_gate(tmp_path / "gate", rea_cli=rea)
    saved = json.loads((tmp_path / "gate" / "result.json").read_text(encoding="utf-8"))

    assert result["status"] == saved["status"] == "blocked"
    assert result["routing"]["route"] == "ghidra_static"
    assert result["routing"]["read_only"] is True
    assert result["local_smoke"] == {"exit_code": 0, "stdout": "nara-fixture:38"}
    assert result["binary_sha256_before"] == _sha256(tmp_path / "gate" / "nara_fixture")
    assert result["binary_sha256_after"] == result["binary_sha256_before"]
    assert result["source_sha256_after"] == result["source_sha256_before"]
    assert result["rea_error"]["code"] == "capability_unavailable"


def test_gate_rejects_success_exit_with_wrong_artifact_hash(tmp_path: Path) -> None:
    forged = {
        "predicate_type": "rea.process-capture",
        "operation": "capture_process_scenario",
        "normalized_result": {
            "manifest": {"selected_executable_sha256": "0" * 64},
            "exit": {"code": 0},
            "frames": [{"data": "nara-fixture:38\n"}],
            "cleanup": {"owned_process_group": "verified", "temporary_root": "removed"},
            "filesystem_effects": [], "truncated": False,
        },
    }
    rea = _rea_stub(tmp_path / "rea", forged, exit_code=0)

    result = run_gate(tmp_path / "gate", rea_cli=rea)

    assert result["status"] == "failed"
    assert result["reason"] == "REA did not bind Evidence to the compiled binary hash"
    assert result["binary_sha256_after"] == result["binary_sha256_before"]


def test_gate_requires_rea_to_parse_and_compare_capture_evidence(tmp_path: Path) -> None:
    rea = tmp_path / "rea"
    rea.write_text(
        "#!/usr/bin/env python3\n"
        "import hashlib, json, pathlib, sys\n"
        "if '--version' in sys.argv:\n"
        "    print('6.7.0')\n"
        "elif 'capture-process' in sys.argv:\n"
        "    scenario = json.loads(pathlib.Path(sys.argv[2]).read_text())\n"
        "    digest = hashlib.sha256(pathlib.Path(scenario['executable']).read_bytes()).hexdigest()\n"
        "    print(json.dumps({'predicate_type': 'rea.process-capture',\n"
        "        'operation': 'capture_process_scenario', 'normalized_result': {\n"
        "        'manifest': {'selected_executable_sha256': digest}, 'exit': {'code': 0},\n"
        "        'frames': [{'data': 'nara-fixture:38\\n'}],\n"
        "        'cleanup': {'owned_process_group': 'verified', 'temporary_root': 'removed'},\n"
        "        'filesystem_effects': [], 'truncated': False}}))\n"
        "else:\n"
        "    print(json.dumps({'code': 'invalid_input', 'message': 'malformed Evidence'}))\n"
        "    raise SystemExit(1)\n",
        encoding="utf-8",
    )
    rea.chmod(0o755)

    result = run_gate(tmp_path / "gate", rea_cli=rea)

    assert result["status"] == "failed"
    assert result["reason"] == "REA rejected its own capture Evidence"
    assert (tmp_path / "gate" / "capture-evidence.json").is_file()
