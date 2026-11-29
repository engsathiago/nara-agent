"""Prove crash recovery for an owned REA capture through Nara's durable stores."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

from evals.rea_recovery_gate.worker import CRASH_AFTER_EVIDENCE, CRASH_WITHOUT_EVIDENCE
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import EffectStatus, Mission, Receipt, Verification, VerificationStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.reverse_lab import ReverseEngineeringLab
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService


REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_SOURCE = REPO_ROOT / "evals" / "reverse_engineering" / "fixture.c"
CRITERION = "REA capture Evidence is verified without a second target launch"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _final_json(stdout: str) -> dict[str, Any] | None:
    for line in reversed(stdout.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and "rea_progress" not in value:
            return value
    return None


def _build_binary(root: Path) -> Path:
    compiler = shutil.which("cc")
    if compiler is None:
        raise RuntimeError("C compiler unavailable")
    binary = root / "nara_fixture"
    compiled = subprocess.run(
        [compiler, str(FIXTURE_SOURCE), "-o", str(binary)],
        cwd=root, capture_output=True, text=True, timeout=20, check=False,
    )
    if compiled.returncode != 0:
        raise RuntimeError(f"owned binary compilation failed: {compiled.stderr[-500:]}")
    return binary


def _prepare_case(root: Path, mode: str, binary: Path, missions: MissionStore) -> Path:
    workdir = root / mode
    workdir.mkdir()
    scenario = {
        "executable": str(binary), "arguments": [], "working_directory": str(workdir),
        "filesystem_observation_paths": [str(binary)],
        "timeout_ms": 5000, "idle_timeout_ms": 5000,
        "limits": {"output_bytes": 8192, "files": 20, "file_bytes": 1048576,
                   "processes": 10, "filesystem_depth": 2},
    }
    (workdir / "scenario.json").write_text(json.dumps(scenario) + "\n", encoding="utf-8")
    mission_id = f"rea-recovery-{mode}"
    missions.create(Mission(
        mission_id=mission_id,
        objective=f"Recover an interrupted owned REA capture ({mode})",
        completion_criteria=[CRITERION], runtime_version="rea-recovery-v1",
    ), actor_id="fixture", idempotency_key=f"{mode}:create")
    missions.transition(mission_id, "planned", idempotency_key=f"{mode}:planned")
    missions.transition(mission_id, "running", idempotency_key=f"{mode}:running")
    ReceiptStore(missions).prepare(Receipt(
        receipt_id=f"capture-{mode}", mission_id=mission_id,
        task_id=f"worker-{mode}", intention="capture the owned binary once",
        agent_id=f"rea-worker-{mode}", tool="rea.capture-process",
        target=str(binary), idempotency_key=f"rea-recovery:{mode}:capture-v1",
    ))
    return workdir


def _run_worker(root: Path, mode: str, workdir: Path, rea_cli: Path) -> int:
    environment = os.environ.copy()
    environment["NARA_HOME"] = str(root / "profile")
    process = subprocess.Popen(  # health: allow HX006 -- wait has a deadline and kills the whole worker group
        [sys.executable, "-m", "evals.rea_recovery_gate.worker",
         "--mode", mode, "--workdir", str(workdir), "--rea-cli", str(rea_cli)],
        cwd=REPO_ROOT, env=environment, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, start_new_session=True,
    )
    try:
        return process.wait(timeout=65)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            return process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)
            raise TimeoutError(f"REA {mode} worker exceeded deadline") from None


def _validate_capture(evidence_path: Path, binary_hash: str, rea_cli: Path) -> tuple[str, str]:
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    capture = evidence.get("normalized_result")
    if (evidence.get("predicate_type") != "rea.process-capture"
            or evidence.get("operation") != "capture_process_scenario"
            or not isinstance(capture, dict)
            or capture.get("manifest", {}).get("selected_executable_sha256") != binary_hash
            or capture.get("exit", {}).get("code") != 0
            or capture.get("truncated") is not False):
        raise ValueError("REA Evidence does not prove this exact binary capture")
    frames = capture.get("frames")
    if not isinstance(frames, list) or "nara-fixture:38" not in "".join(
        frame.get("data", "") for frame in frames if isinstance(frame, dict)
    ):
        raise ValueError("REA Evidence lacks the fixture output")
    compared = subprocess.run(
        [str(rea_cli), "compare-process-captures", str(evidence_path), str(evidence_path),
         "--format", "json"],
        capture_output=True, text=True, timeout=20, check=False,
    )
    comparison = _final_json(compared.stdout)
    if compared.returncode != 0 or comparison is None:
        raise ValueError("REA rejected stored capture Evidence")
    dimensions = comparison.get("normalized_result")
    if (comparison.get("predicate_type") != "rea.process-comparison"
            or not isinstance(dimensions, dict)
            or any(dimensions.get(key) != "unchanged"
                   for key in ("terminal", "interaction", "exit", "filesystem"))
            or dimensions.get("process") not in {"unchanged", "unknown"}):
        raise ValueError("REA comparison has divergent or incomplete observed dimensions")
    return str(evidence["evidence_id"]), _sha256(evidence_path)


def _resume_case(root: Path, mode: str, binary_hash: str, rea_cli: Path) -> dict[str, Any]:
    mission_id = f"rea-recovery-{mode}"
    receipt_id = f"capture-{mode}"
    missions = MissionStore(root / "missions.db")
    receipts = ReceiptStore(missions)
    receipt = receipts.get(mission_id, receipt_id)
    if receipt is None:
        raise RuntimeError("prepared REA capture receipt missing after restart")
    if receipt.effect_status is EffectStatus.CONFIRMED:
        return {"status": "passed", "receipt_status": "confirmed"}
    if receipt.effect_status is EffectStatus.UNKNOWN:
        return {"status": "reconcile_required", "receipt_status": "unknown"}
    if receipt.effect_status is not EffectStatus.PENDING:
        raise RuntimeError("unexpected REA receipt status")

    evidence_path = root / mode / "capture-evidence.json"
    validated: tuple[str, str] | None = None
    if evidence_path.is_file():
        try:
            validated = _validate_capture(evidence_path, binary_hash, rea_cli)
        except (ValueError, OSError, json.JSONDecodeError, subprocess.TimeoutExpired):
            validated = None
    if validated is None:
        receipts.settle(
            mission_id, receipt_id, EffectStatus.UNKNOWN,
            error="capture outcome lacks validated durable REA Evidence",
            verification_method="fresh-process evidence reconciliation",
            idempotency_key=f"{mode}:uncertain",
        )
        missions.transition(mission_id, "needs_input", idempotency_key=f"{mode}:needs-input")
        return {"status": "reconcile_required", "receipt_status": "unknown"}

    evidence_id, evidence_sha = validated
    artifacts = ArtifactStore(missions, root / "artifacts")
    artifact = artifacts.put_file(
        mission_id, evidence_path, producer_id=f"rea-worker-{mode}",
        media_type="application/json", metadata={"rea_evidence_id": evidence_id},
    )
    receipts.settle(
        mission_id, receipt_id, EffectStatus.CONFIRMED,
        observed_result={"evidence_sha256": evidence_sha, "reconciled_after_restart": True},
        artifact_ids=[artifact.artifact_id], destination_operation_id=evidence_id,
        verification_method="REA self-comparison and executable SHA-256",
        verification_status=VerificationStatus.PASS,
        idempotency_key=f"{mode}:confirmed",
    )
    VerificationService(missions, artifacts).record(Verification(
        verification_id=f"verify-{mode}", mission_id=mission_id,
        criterion=CRITERION, verifier_id="independent-recovery-verifier",
        executor_id=f"rea-worker-{mode}", status=VerificationStatus.PASS,
        evidence_artifact_ids=[artifact.artifact_id],
        method="reopen REA Evidence, self-compare, and match original binary hash",
        explanation="capture survived worker crash and was not repeated",
    ))
    missions.transition(mission_id, "verifying", idempotency_key=f"{mode}:verifying")
    missions.transition(mission_id, "completed", idempotency_key=f"{mode}:completed")
    return {"status": "passed", "receipt_status": "confirmed",
            "artifact_id": artifact.artifact_id, "evidence_id": evidence_id}


def run_gate(root: Path, rea_cli: Path) -> dict[str, Any]:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    result: dict[str, Any] = {"gate": "REA B2 capture recovery after worker crash", "status": "blocked"}
    binary: Path | None = None
    try:
        version = subprocess.run([str(rea_cli), "--version"], capture_output=True,
                                 text=True, timeout=10, check=False)
        if version.returncode != 0 or version.stdout.strip() != "6.7.0":
            raise RuntimeError("REA CLI 6.7.0 unavailable")
        binary = _build_binary(root)
        binary_hash = _sha256(binary)
        routed = ReverseEngineeringLab(root / "reverse-lab.db").route(
            binary, scope_statement="Nara-owned REA recovery fixture; read-only target",
            user_attested_authorized=True,
        )
        if routed["route"] != "ghidra_static" or routed["target_hash"] != binary_hash:
            raise RuntimeError("Nara reverse route did not bind the owned binary")
        result["binary_sha256_before"] = binary_hash
        missions = MissionStore(root / "missions.db")
        for mode, expected_exit in (("known", CRASH_AFTER_EVIDENCE),
                                    ("unknown", CRASH_WITHOUT_EVIDENCE)):
            workdir = _prepare_case(root, mode, binary, missions)
            exit_code = _run_worker(root, mode, workdir, rea_cli)
            if exit_code != expected_exit:
                error_file = workdir / "worker-error.json"
                detail = error_file.read_text(encoding="utf-8") if error_file.exists() else "no worker diagnostic"
                raise RuntimeError(f"REA {mode} worker exited {exit_code}: {detail}")
            first = _resume_case(root, mode, binary_hash, rea_cli)
            event_count = len(MissionStore(root / "missions.db").events(f"rea-recovery-{mode}"))
            second = _resume_case(root, mode, binary_hash, rea_cli)
            events_after_retry = len(MissionStore(root / "missions.db").events(f"rea-recovery-{mode}"))
            attempts = int((workdir / "capture-attempts.txt").read_text(encoding="utf-8"))
            mission = MissionStore(root / "missions.db").reconstruct(f"rea-recovery-{mode}")
            result[mode] = {**first, "repeat_status": second["status"],
                            "mission_status": mission.status.value,
                            "capture_attempts": attempts, "worker_exit_code": exit_code,
                            "event_count": event_count,
                            "event_count_after_retry": events_after_retry}
        known = result["known"]
        unknown = result["unknown"]
        if (known["status"] == "passed" and known["mission_status"] == "completed"
                and unknown["status"] == "reconcile_required"
                and unknown["mission_status"] == "needs_input"
                and all(case["capture_attempts"] == 1
                        and case["event_count"] == case["event_count_after_retry"]
                        for case in (known, unknown))):
            result.update(status="passed", reason="known capture reconciled; unknown capture held without retry")
        else:
            result.update(status="failed", reason="recovery invariants failed")
        return result
    except (OSError, RuntimeError, TimeoutError, subprocess.TimeoutExpired) as exc:
        result["reason"] = str(exc)
        return result
    finally:
        if binary is not None and binary.exists():
            result["binary_sha256_after"] = _sha256(binary)
            if (result.get("binary_sha256_before") is not None
                    and result["binary_sha256_after"] != result["binary_sha256_before"]):
                result.update(status="failed", reason="owned binary changed during capture")
        (root / "result.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--rea-cli", type=Path, required=True)
    args = parser.parse_args()
    result = run_gate(args.root, args.rea_cli)
    print(json.dumps({"status": result["status"], "reason": result.get("reason"),
                      "result": str(args.root.resolve() / "result.json")}, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
