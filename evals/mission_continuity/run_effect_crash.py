"""Kill a real file-tool worker after its effect, then reconcile a pending receipt."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time


MISSION_ID = "effect-crash-window"
TASK_ID = "report-task"
CALL_ID = "report-write"
CRITERION = "report matches expected bytes"
CONTENT = "Nara survived the effect window.\n"
REPO = Path(__file__).resolve().parents[2]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _events(store, kind: str) -> int:
    return sum(event.event_type == kind for event in store.events(MISSION_ID))


def _effect_child(output: Path) -> None:
    from plugins.mission_control.contracts import Mission
    from plugins.mission_control.effect_hooks import pre_tool_call
    from plugins.mission_control.store import MissionStore
    from tools.file_tools import write_file_tool

    target = output / "workspace" / "report.txt"
    target.parent.mkdir()
    store = MissionStore.open_default()
    store.create(Mission(mission_id=MISSION_ID, objective="Write one durable report",
                         completion_criteria=[CRITERION]), idempotency_key="effect-crash:create")
    store.transition(MISSION_ID, "planned", idempotency_key="effect-crash:planned")
    store.transition(MISSION_ID, "running", idempotency_key="effect-crash:running")
    store.request_task(MISSION_ID, "report", {"title": "Write report"})
    store.link_task(MISSION_ID, "report", TASK_ID, "in_progress")
    pre_tool_call(tool_name="write_file", args={"path": str(target), "content": CONTENT},
                  task_id=TASK_ID, session_id="effect-worker", tool_call_id=CALL_ID)
    _require(_events(store, "mission.receipt_prepared") == 1, "intent was not durable before effect")
    attempts = output / "effect-attempts.txt"
    attempts.write_text("write_file\n", encoding="utf-8")
    response = json.loads(write_file_tool(str(target), CONTENT, task_id=TASK_ID))
    _require(not response.get("error") and target.read_text(encoding="utf-8") == CONTENT,
             f"file tool did not apply effect: {response}")
    # The checkpoint is published only after the file tool has returned. The
    # parent kills this process before post_tool_call can settle its receipt.
    pending = output / "effect-applied.pending"
    pending.write_text(json.dumps({"worker_pid": os.getpid(), "target": str(target)}), encoding="utf-8")
    pending.replace(output / "effect-applied.json")
    threading.Event().wait()


def _resume_child(output: Path) -> dict:
    from plugins.mission_control.artifacts import ArtifactStore
    from plugins.mission_control.contracts import EffectStatus, Verification
    from plugins.mission_control.receipts import ReceiptStore
    from plugins.mission_control.store import MissionStore
    from plugins.mission_control.supervisor import MissionSupervisor
    from plugins.mission_control.verification import VerificationService

    target = output / "workspace" / "report.txt"
    store = MissionStore.open_default()
    receipts = ReceiptStore(store)
    original = store.reconstruct(MISSION_ID)
    _require(store.verify_projection(MISSION_ID), "mission projection differs from event log")
    _require(original.status.value == "running", "mission did not survive the worker")
    _require(_events(store, "mission.receipt_prepared") == 1
             and _events(store, "mission.receipt_settled") == 0,
             "crash did not leave one pending receipt")
    receipt_id, = original.receipts
    pending = receipts.get(MISSION_ID, receipt_id)
    _require(pending.effect_status is EffectStatus.PENDING, "receipt settled before crash")
    flagged = MissionSupervisor(store).flag_preexisting_effects(started_at=datetime.now(UTC))
    flagged_mission = store.get(MISSION_ID)
    _require(flagged == [MISSION_ID] and flagged_mission.status.value == "needs_input"
             and len(flagged_mission.diagnostics) == 1,
             "restarted supervisor did not stop the unresolved mission")

    # Read the destination in this new interpreter. Never call write_file again:
    # a pending receipt alone cannot establish whether its effect happened.
    observed = target.read_bytes()
    digest = hashlib.sha256(observed).hexdigest()
    expected = hashlib.sha256(CONTENT.encode("utf-8")).hexdigest()
    _require(digest == expected, "destination observation disagrees with expected report")
    receipts.settle(MISSION_ID, receipt_id, EffectStatus.CONFIRMED,
                    observed_result={"sha256": digest, "reconciled_after_restart": True},
                    verification_method="independent destination read and SHA-256",
                    idempotency_key="effect-crash:reconciled")
    store.transition(MISSION_ID, "running", idempotency_key="effect-crash:resume-after-observation")
    artifacts = ArtifactStore(store, Path(store.path).parent / "artifacts")
    artifact = artifacts.put_file(MISSION_ID, target, producer_id="effect-worker", media_type="text/plain")
    verifier = VerificationService(store, artifacts)
    verifier.record(Verification(
        verification_id="report-observation", mission_id=MISSION_ID, criterion=CRITERION,
        verifier_id="recovery-verifier", executor_id="effect-worker",
        status="pass", evidence_artifact_ids=[artifact.artifact_id],
        method="independent destination bytes and content-addressed artifact",
        explanation=f"Observed expected SHA-256 {digest} after restart.",
    ))
    store.record_task_status(TASK_ID, "done", idempotency_key="effect-crash:task-done")
    store.transition(MISSION_ID, "verifying", idempotency_key="effect-crash:verifying")
    store.transition(MISSION_ID, "completed", idempotency_key="effect-crash:completed")
    _require(not verifier.blockers(MISSION_ID) and store.verify_projection(MISSION_ID),
             "recovered mission failed completion verification")
    _require(_events(store, "mission.receipt_prepared") == 1
             and _events(store, "mission.receipt_settled") == 1,
             "recovery duplicated receipt events")
    _require((output / "effect-attempts.txt").read_text(encoding="utf-8").splitlines()
             == ["write_file"], "effect was attempted more than once")
    return {"status": "passed", "mission_status": "completed", "effect_attempt_count": 1,
            "recovery_status": "needs_input", "diagnostic_count": 1,
            "prepared_receipt_events": 1, "settled_receipt_events": 1,
            "receipt_status": receipts.get(MISSION_ID, receipt_id).effect_status.value,
            "observed_sha256": digest, "artifact_id": artifact.artifact_id,
            "verification_status": "pass", "recovery_pid": os.getpid()}


def run(output: Path) -> dict:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    home = output / "profile"
    home.mkdir()
    user = output / "user"
    user.mkdir()
    env = {key: os.environ[key] for key in ("PATH", "LANG", "TZ", "SYSTEMROOT", "WINDIR",
                                          "COMSPEC", "TEMP", "TMP", "PATHEXT", "USERPROFILE")
           if key in os.environ}
    env.update({"NARA_HOME": str(home), "HOME": str(user), "PYTHONPATH": str(REPO),
                "NARA_DISABLE_LAZY_INSTALLS": "1"})
    with (output / "effect-worker.log").open("w", encoding="utf-8") as log:
        child = subprocess.Popen([sys.executable, "-m", "evals.mission_continuity.run_effect_crash",
                                  "--effect-child", str(output)], cwd=REPO, env=env,
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        try:
            checkpoint = output / "effect-applied.json"
            deadline = time.monotonic() + 60
            while not checkpoint.exists() and time.monotonic() < deadline:
                _require(child.poll() is None,
                         f"effect worker exited before checkpoint: {log.name}: {Path(log.name).read_text()[-1500:]}")
                threading.Event().wait(0.05)
            _require(checkpoint.exists(), "effect worker did not reach the crash window")
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=10)
    _require(child.returncode == -signal.SIGKILL, "effect worker was not killed")
    resumed = subprocess.run([sys.executable, "-m", "evals.mission_continuity.run_effect_crash",
                              "--resume-child", str(output)], cwd=REPO, env=env,
                             capture_output=True, text=True, check=False, timeout=60)
    _require(resumed.returncode == 0, f"recovery failed: {resumed.stderr[-2000:]}")
    result = json.loads(resumed.stdout)
    result.update({"crash_point": "after_file_effect_before_receipt_settlement",
                   "crashed_pid": child.pid, "crash_signal": "SIGKILL"})
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--effect-child", type=Path, help=argparse.SUPPRESS)
    mode.add_argument("--resume-child", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.effect_child:
        _effect_child(args.effect_child)
        return 0
    result = _resume_child(args.resume_child) if args.resume_child else run(args.output)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
