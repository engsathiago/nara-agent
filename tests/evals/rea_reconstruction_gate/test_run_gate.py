"""Reconstruction must agree with the original and stay bound to REA Evidence."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from evals.rea_reconstruction_gate.run_gate import HERE, _sha256, run_gate


pytestmark = pytest.mark.platforms("posix")


def _owned_binary(tmp_path: Path) -> Path:
    compiler = shutil.which("cc")
    if compiler is None:
        pytest.skip("C compiler unavailable for owned fixture")
    original = tmp_path / "original"
    source = HERE.parent / "reverse_engineering" / "fixture.c"
    subprocess.run([compiler, str(source), "-o", str(original)], check=True, timeout=20)
    return original


def _b2_receipts(tmp_path: Path, original: Path) -> tuple[Path, Path]:
    digest = _sha256(original)
    result = tmp_path / "b2-result.json"
    evidence = tmp_path / "b2-evidence.json"
    result.write_text(json.dumps({
        "status": "passed", "rea_version": "6.7.0",
        "binary_sha256_before": digest, "binary_sha256_after": digest,
        "routing": {"route": "ghidra_static"}, "rea_evidence_id": "ev_fixture",
        "comparison": {"terminal": "unchanged", "interaction": "unchanged",
                       "exit": "unchanged", "filesystem": "unchanged", "process": "unknown"},
    }), encoding="utf-8")
    evidence.write_text(json.dumps({
        "evidence_id": "ev_fixture", "predicate_type": "rea.process-capture",
        "operation": "capture_process_scenario",
        "normalized_result": {
            "manifest": {"selected_executable_sha256": digest},
            "exit": {"code": 0}, "truncated": False,
            "frames": [{"data": "nara-fixture:38\r\n"}],
        },
    }), encoding="utf-8")
    return result, evidence


def test_frozen_cases_match_original_and_isolated_reconstruction(tmp_path: Path) -> None:
    original = _owned_binary(tmp_path)
    result_path, evidence_path = _b2_receipts(tmp_path, original)

    result = run_gate(original, result_path, evidence_path, tmp_path / "gate")

    assert result["status"] == "passed"
    assert all(case["passed"] for case in result["cli_observations"])
    assert all(probe["observed"] == probe["expected"]
               for probe in result["static_transform_observations"])
    assert result["original_sha256_after"] == result["provenance"]["original_sha256"]
    assert result["claim_scope"] == "reachable_cli_behavior_only"


def test_reconstruction_divergence_fails_gate(tmp_path: Path) -> None:
    original = _owned_binary(tmp_path)
    result_path, evidence_path = _b2_receipts(tmp_path, original)
    changed_solution = tmp_path / "changed_solution.py"
    changed_solution.write_text(
        "def transform(value): return 3 + 7 * value\n"
        "if __name__ == '__main__': print('nara-fixture:39')\n",
        encoding="utf-8",
    )

    result = run_gate(
        original, result_path, evidence_path, tmp_path / "gate",
        reconstruction_path=changed_solution,
    )

    assert result["status"] == "failed"
    assert result["reason"] == "original and reconstruction differ on frozen CLI cases"
    assert any(not case["passed"] for case in result["cli_observations"])


def test_evidence_from_different_binary_cannot_authorize_comparison(tmp_path: Path) -> None:
    original = _owned_binary(tmp_path)
    result_path, evidence_path = _b2_receipts(tmp_path, original)
    receipt = json.loads(result_path.read_text(encoding="utf-8"))
    receipt["binary_sha256_after"] = "0" * 64
    result_path.write_text(json.dumps(receipt), encoding="utf-8")

    result = run_gate(original, result_path, evidence_path, tmp_path / "gate")

    assert result["status"] == "failed"
    assert "not bound to this original binary" in result["reason"]
    assert "cli_observations" not in result
