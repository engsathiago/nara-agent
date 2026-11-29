"""Compare a standalone reconstruction with a REA-proven owned binary fixture."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
CASES_PATH = HERE / "cases.json"
RECONSTRUCTION_PATH = HERE / "reconstruction" / "agent.py"
FROZEN_CASES_SHA256 = "53e1b74fb167faf80d85f962853c7f132406bcb79b1453ea0f53eba11a32cad5"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_b2(original: Path, result_path: Path, evidence_path: Path) -> dict[str, str]:
    prior = json.loads(result_path.read_text(encoding="utf-8"))
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    digest = _sha256(original)
    if (prior.get("status") != "passed" or prior.get("rea_version") != "6.7.0"
            or prior.get("binary_sha256_before") != digest
            or prior.get("binary_sha256_after") != digest
            or prior.get("routing", {}).get("route") != "ghidra_static"
            or prior.get("rea_evidence_id") != evidence.get("evidence_id")):
        raise ValueError("B2 result is not bound to this original binary and REA Evidence")
    if (evidence.get("predicate_type") != "rea.process-capture"
            or evidence.get("operation") != "capture_process_scenario"):
        raise ValueError("B2 Evidence is not a REA process capture")
    capture = evidence.get("normalized_result")
    if not isinstance(capture, dict) or capture.get("manifest", {}).get("selected_executable_sha256") != digest:
        raise ValueError("B2 capture did not bind to the original binary hash")
    if capture.get("exit", {}).get("code") != 0 or capture.get("truncated") is not False:
        raise ValueError("B2 capture did not prove a complete successful execution")
    frames = capture.get("frames")
    if not isinstance(frames, list) or "nara-fixture:38" not in "".join(
        frame.get("data", "") for frame in frames if isinstance(frame, dict)
    ):
        raise ValueError("B2 capture lacks the default observed output")
    comparison = prior.get("comparison")
    if not isinstance(comparison, dict) or any(
        comparison.get(key) != "unchanged"
        for key in ("terminal", "interaction", "exit", "filesystem")
    ):
        raise ValueError("B2 comparison did not preserve observed dimensions")
    return {
        "original_sha256": digest,
        "b2_result_sha256": _sha256(result_path),
        "b2_evidence_sha256": _sha256(evidence_path),
        "b2_evidence_id": evidence["evidence_id"],
    }


def _observe(command: list[str], cwd: Path, environment: dict[str, str]) -> dict[str, Any]:
    completed = subprocess.run(
        command, cwd=cwd, env=environment, capture_output=True,
        text=True, timeout=5, check=False,
    )
    return {
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "exit_code": completed.returncode,
    }


def _transform_observations(solution: Path, probes: list[dict[str, int]]) -> list[dict[str, int]]:
    spec = importlib.util.spec_from_file_location("nara_b3_reconstruction", solution)
    if spec is None or spec.loader is None:
        raise ValueError("cannot load isolated reconstruction")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    transform = getattr(module, "transform", None)
    if not callable(transform):
        raise ValueError("reconstruction does not expose transform")
    return [{"input": probe["input"], "expected": probe["expected"],
             "observed": transform(probe["input"])} for probe in probes]


def run_gate(
    original: Path, b2_result: Path, b2_evidence: Path, output_dir: Path,
    *, reconstruction_path: Path = RECONSTRUCTION_PATH,
) -> dict[str, Any]:
    original = original.resolve(strict=True)
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=False)
    if _sha256(CASES_PATH) != FROZEN_CASES_SHA256:
        raise ValueError("B3 cases changed after the pre-implementation freeze")
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    result: dict[str, Any] = {
        "gate": "B3 reconstruction of owned fixture CLI behavior",
        "status": "failed", "claim_scope": "reachable_cli_behavior_only",
        "cases_sha256": _sha256(CASES_PATH),
        "static_reference": cases["evidence"]["static_reference"],
        "static_reference_sha256": _sha256(
            HERE.parents[1] / cases["evidence"]["static_reference"]
        ),
        "unproved": [
            "original transform for inputs other than its internal constant 5",
            "general reverse engineering of other binaries",
            "B2 interruption recovery and Android/firmware providers",
        ],
    }
    solution_copy = output_dir / "reconstruction" / "agent.py"
    original_before = _sha256(original)
    solution_before = _sha256(reconstruction_path)
    try:
        result["provenance"] = _validate_b2(original, b2_result, b2_evidence)
        solution_copy.parent.mkdir()
        shutil.copy2(reconstruction_path, solution_copy)
        if _sha256(solution_copy) != solution_before:
            result["reason"] = "isolated reconstruction copy does not match source"
            return result
        result["reconstruction_sha256"] = solution_before
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        observations = []
        for case in cases["cli_cases"]:
            cwd = output_dir if case["working_directory"] == "root" else output_dir / "child"
            cwd.mkdir(exist_ok=True)
            case_environment = {**environment, **case["environment"]}
            observed_original = _observe([str(original), *case["arguments"]], cwd, case_environment)
            observed_reconstruction = _observe(
                [sys.executable, str(solution_copy), *case["arguments"]], cwd, case_environment,
            )
            expected = {
                "stdout": case["expected_stdout"], "stderr": "",
                "exit_code": case["expected_exit_code"],
            }
            passed = observed_original == expected and observed_reconstruction == expected
            observations.append({
                "id": case["id"], "arguments": case["arguments"],
                "working_directory": case["working_directory"],
                "original": observed_original, "reconstruction": observed_reconstruction,
                "passed": passed,
            })
        result["cli_observations"] = observations
        transforms = _transform_observations(solution_copy, cases["static_transform_cases"])
        result["static_transform_observations"] = transforms
        if not all(item["passed"] for item in observations):
            result["reason"] = "original and reconstruction differ on frozen CLI cases"
            return result
        if not all(item["observed"] == item["expected"] for item in transforms):
            result["reason"] = "reconstructed transform differs from static REA interpretation"
            return result
        result.update(status="passed", reason="frozen reachable CLI cases matched original and reconstruction")
        return result
    except (OSError, ValueError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        result["reason"] = str(exc)
        return result
    finally:
        result["original_sha256_after"] = _sha256(original)
        result["reconstruction_sha256_after"] = _sha256(reconstruction_path)
        if (result["original_sha256_after"] != original_before
                or result["reconstruction_sha256_after"] != solution_before):
            result.update(status="failed", reason="original or reconstruction source changed during gate")
        (output_dir / "result.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--b2-result", type=Path, required=True)
    parser.add_argument("--b2-evidence", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    result = run_gate(args.original, args.b2_result, args.b2_evidence, args.output_dir)
    print(json.dumps({"status": result["status"], "reason": result.get("reason"),
                      "result": str(args.output_dir.resolve() / "result.json")}, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
