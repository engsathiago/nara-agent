"""Run an owned binary through Nara routing and REA's bounded process capture.

The gate is intentionally fail-closed: a local smoke observation is recorded, but
only canonical REA process Evidence can pass the B2 capture requirement.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from plugins.mission_control.reverse_lab import ReverseEngineeringLab

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_SOURCE = REPO_ROOT / "evals" / "reverse_engineering" / "fixture.c"
EXPECTED_OUTPUT = "nara-fixture:38"
REA_VERSION = "6.7.0"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(
    command: list[str], *, cwd: Path, timeout: int = 20,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, cwd=cwd, capture_output=True, text=True,
        timeout=timeout, check=False, env=env,
    )


def _final_json(stdout: str) -> dict[str, Any] | None:
    for line in reversed(stdout.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and "rea_progress" not in value:
            return value
    return None


def _capture_proof(evidence: dict[str, Any], binary_sha256: str) -> tuple[bool, str]:
    if evidence.get("predicate_type") != "rea.process-capture":
        return False, "REA did not return process-capture Evidence"
    if evidence.get("operation") != "capture_process_scenario":
        return False, "REA returned an unexpected operation"
    capture = evidence.get("normalized_result")
    if not isinstance(capture, dict):
        return False, "REA Evidence has no process capture"
    manifest = capture.get("manifest")
    if not isinstance(manifest, dict) or manifest.get("selected_executable_sha256") != binary_sha256:
        return False, "REA did not bind Evidence to the compiled binary hash"
    exit_observation = capture.get("exit")
    if not isinstance(exit_observation, dict) or exit_observation.get("code") != 0:
        return False, "captured process did not exit successfully"
    frames = capture.get("frames")
    if not isinstance(frames, list) or EXPECTED_OUTPUT not in "".join(
        frame.get("data", "") for frame in frames if isinstance(frame, dict)
    ):
        return False, "captured frames do not contain the expected fixture output"
    cleanup = capture.get("cleanup")
    if not isinstance(cleanup, dict) or cleanup.get("owned_process_group") != "verified" or cleanup.get("temporary_root") != "removed":
        return False, "REA did not prove process cleanup"
    filesystem_effects = capture.get("filesystem_effects")
    if not isinstance(filesystem_effects, list) or any(
        not isinstance(effect, dict) or effect.get("status") != "unchanged"
        for effect in filesystem_effects
    ):
        return False, "REA observed a changed or unknown filesystem effect"
    if capture.get("truncated") is not False:
        return False, "REA capture was truncated or truncation is unknown"
    return True, "verified"


def run_gate(output_dir: Path, *, rea_cli: Path | None = None) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=False)
    binary = output_dir / "nara_fixture"
    result: dict[str, Any] = {
        "gate": "B2 controlled runtime on owned local binary",
        "status": "blocked",
        "source": str(FIXTURE_SOURCE),
        "source_sha256_before": _sha256(FIXTURE_SOURCE),
    }

    try:
        compiler = shutil.which("cc")
        if compiler is None:
            result["reason"] = "C compiler unavailable"
            return result
        built = _run([compiler, str(FIXTURE_SOURCE), "-o", str(binary)], cwd=output_dir)
        if built.returncode != 0:
            result["reason"] = "owned binary compilation failed"
            result["compiler_stderr"] = built.stderr[-2000:]
            return result

        binary_sha256 = _sha256(binary)
        result["binary_sha256_before"] = binary_sha256
        lab = ReverseEngineeringLab(output_dir / "reverse-lab.db")
        routed = lab.route(
            binary,
            scope_statement="Nara-owned B2 local binary fixture; observation only",
            user_attested_authorized=True,
        )
        result["routing"] = {
            "investigation_id": routed["investigation_id"],
            "target_type": routed["target_type"],
            "route": routed["route"],
            "read_only": routed["read_only"],
        }
        if routed["route"] != "ghidra_static" or routed["target_hash"] != binary_sha256:
            result.update(status="failed", reason="Nara route did not bind to the binary hash")
            return result

        smoke = _run([str(binary)], cwd=output_dir, timeout=5)
        result["local_smoke"] = {"exit_code": smoke.returncode, "stdout": smoke.stdout.strip()}
        if smoke.returncode != 0 or smoke.stdout.strip() != EXPECTED_OUTPUT:
            result.update(status="failed", reason="owned binary smoke observation failed")
            return result

        scenario = {
            "executable": str(binary), "arguments": [], "working_directory": str(output_dir),
            "filesystem_observation_paths": [str(binary)],
            "timeout_ms": 5000, "idle_timeout_ms": 5000,
            "limits": {"output_bytes": 8192, "files": 20, "file_bytes": 1048576,
                       "processes": 10, "filesystem_depth": 2},
        }
        scenario_path = output_dir / "scenario.json"
        scenario_path.write_text(json.dumps(scenario, indent=2) + "\n", encoding="utf-8")
        result["scenario_sha256"] = _sha256(scenario_path)

        command = str(rea_cli) if rea_cli is not None else shutil.which("rea")
        if command is None:
            result["reason"] = "REA CLI unavailable"
            return result
        version = _run([command, "--version"], cwd=output_dir)
        result["rea_version"] = version.stdout.strip()
        if version.returncode != 0 or version.stdout.strip() != REA_VERSION:
            result["reason"] = f"REA {REA_VERSION} required for this gate"
            return result

        rea_environment = os.environ.copy()
        module_cache = output_dir / "rea-module-cache"
        rea_environment["REA_DARWIN_MODULE_CACHE_PATH"] = str(module_cache)
        result["rea_module_cache_path"] = str(module_cache)
        try:
            captured = _run([command, "capture-process", str(scenario_path), "--format", "json"],
                            cwd=output_dir, timeout=25, env=rea_environment)
        except subprocess.TimeoutExpired:
            result["reason"] = "REA capture timed out; no verified Evidence"
            return result
        (output_dir / "rea-stdout.jsonl").write_text(captured.stdout, encoding="utf-8")
        (output_dir / "rea-stderr.jsonl").write_text(captured.stderr, encoding="utf-8")
        result["rea_exit_code"] = captured.returncode
        evidence = _final_json(captured.stdout)
        if captured.returncode != 0:
            result["reason"] = "REA capture failed; see rea-stdout.jsonl"
            if evidence is not None:
                result["rea_error"] = {key: evidence.get(key) for key in ("code", "category", "message")}
            return result
        if evidence is None:
            result.update(status="failed", reason="REA exited 0 without JSON Evidence")
            return result
        verified, reason = _capture_proof(evidence, binary_sha256)
        if not verified:
            result.update(status="failed", reason=reason)
            return result
        evidence_path = output_dir / "capture-evidence.json"
        evidence_path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        compared = _run(
            [command, "compare-process-captures", str(evidence_path), str(evidence_path),
             "--format", "json"],
            cwd=output_dir,
        )
        (output_dir / "rea-comparison.jsonl").write_text(compared.stdout, encoding="utf-8")
        comparison = _final_json(compared.stdout)
        if compared.returncode != 0 or comparison is None:
            result.update(status="failed", reason="REA rejected its own capture Evidence")
            return result
        comparison_result = comparison.get("normalized_result")
        if comparison.get("predicate_type") != "rea.process-comparison" or not isinstance(comparison_result, dict):
            result.update(status="failed", reason="REA returned an invalid comparison")
            return result
        result["comparison"] = {
            key: comparison_result.get(key)
            for key in ("status", "terminal", "interaction", "exit", "filesystem", "process")
        }
        result["limitations"] = comparison_result.get("limitations", [])
        observed_dimensions = ("terminal", "interaction", "exit", "filesystem")
        if (any(comparison_result.get(key) != "unchanged" for key in observed_dimensions)
                or comparison_result.get("process") not in {"unchanged", "unknown"}
                or comparison_result.get("status") not in {"unchanged", "unknown"}):
            result.update(status="blocked", reason="REA comparison has divergent or incomplete observed dimensions")
            return result
        result.update(
            status="passed",
            reason="bounded local observation verified; unknown process coverage is recorded",
            rea_evidence_id=evidence.get("evidence_id"),
        )
        return result
    finally:
        result["binary_sha256_after"] = _sha256(binary) if binary.is_file() else None
        result["source_sha256_after"] = _sha256(FIXTURE_SOURCE)
        if result["source_sha256_after"] != result["source_sha256_before"] or (
            result.get("binary_sha256_before") is not None
            and result["binary_sha256_after"] != result["binary_sha256_before"]
        ):
            result.update(status="failed", reason="owned source or binary changed during observation")
        (output_dir / "result.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--rea-cli", type=Path, help="Exact installed REA CLI executable, without npx download")
    args = parser.parse_args()
    result = run_gate(args.output_dir, rea_cli=args.rea_cli)
    print(json.dumps({"status": result["status"], "reason": result.get("reason"),
                      "result": str(args.output_dir.resolve() / "result.json")}, ensure_ascii=False))
    return {"passed": 0, "failed": 1, "blocked": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
