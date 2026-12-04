"""Kill a model-led browser tool after its POST and reconcile in a new process."""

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
from typing import Any, Callable

from evals.computer_control_gate.run_gate import _server, _state
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import EffectStatus, Mission, Verification, VerificationStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore
from plugins.mission_control.supervisor import MissionSupervisor
from plugins.mission_control.verification import VerificationService


MISSION_ID = "owned-model-browser-crash-v1"
TASK_ID = "owned-model-browser-crash-task"
SESSION_ID = "owned-model-browser-crash-agent"
CRITERION = "One browser POST survives model process death before receipt settlement"
REPO = Path(__file__).resolve().parents[2]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _browser_receipts(mission) -> list[dict[str, Any]]:
    return [payload for payload in mission.receipts.values() if payload.get("tool") == "browser_exec"]


def _effect_child(root: Path, url: str) -> None:
    from evals.computer_control_gate.run_model_browser import _cloud_key
    import model_tools
    from nara_state import SessionDB
    from run_agent import AIAgent

    store = MissionStore.open_default()
    store.create(Mission(mission_id=MISSION_ID, objective=CRITERION,
        completion_criteria=[CRITERION], session_id=SESSION_ID,
        runtime_version="model-browser-crash-v1"),
        actor_id="fixture", idempotency_key="model-browser-crash:create")
    store.transition(MISSION_ID, "planned", idempotency_key="model-browser-crash:planned")
    store.transition(MISSION_ID, "running", idempotency_key="model-browser-crash:running")
    store.request_task(MISSION_ID, "submit", {"title": CRITERION})
    store.link_task(MISSION_ID, "submit", TASK_ID, "running")

    original_post = model_tools._emit_post_tool_call_hook

    def stop_before_receipt(**kwargs: Any) -> None:
        if (kwargs.get("function_name") == "browser_exec"
                and "nara-owned-commit:1" in str(kwargs.get("result"))
                and _state(url) == 1):
            mission = store.get(MISSION_ID)
            pending = [item for item in _browser_receipts(mission)
                       if item["effect_status"] == "pending"]
            _require(len(pending) == 1, "effect arrived without exactly one durable pending browser receipt")
            checkpoint = root / "effect-applied.pending"
            checkpoint.write_text(json.dumps({
                "worker_pid": os.getpid(), "receipt_id": pending[0]["receipt_id"],
                "tool_call_id": kwargs.get("tool_call_id"), "submissions": 1,
                "result_sha256": hashlib.sha256(str(kwargs["result"]).encode()).hexdigest(),
            }), encoding="utf-8")
            checkpoint.replace(root / "effect-applied.json")
            threading.Event().wait()  # parent SIGKILL lands before the real post-tool hook
        original_post(**kwargs)

    model_tools._emit_post_tool_call_hook = stop_before_receipt
    db = SessionDB(db_path=Path(os.environ["NARA_HOME"]) / "state.db")
    agent = AIAgent(provider="ollama-cloud", base_url="https://ollama.com/v1",
        api_key=_cloud_key(), model="glm-5.3-flash:cloud", session_db=db,
        session_id=SESSION_ID, quiet_mode=True, platform="cli",
        enabled_toolsets=["terminal", "browser"], max_iterations=5,
        run_budget_seconds=120, max_tokens=500, skip_context_files=True,
        skip_memory=True, skip_background_review=True, save_trajectories=False,
        cwd=str(root))
    agent.run_conversation(
        f"Use somente browser_exec para abrir {url}, clicar uma única vez no botão "
        "Confirmar e ler o resultado. Não use terminal nem HTTP direto.", task_id=TASK_ID)
    raise RuntimeError("model finished without reaching the browser effect crash checkpoint")


def _browser_read(url: str) -> dict[str, Any]:
    from model_tools import handle_function_call

    raw = handle_function_call("browser_exec", {
        "code": (f"new_tab({(url + 'state')!r})\nwait_for_load()\n"
                 "print(js('document.body.innerText'))"),
        "session": "nara-browser-crash-recovery", "timeout_s": 90,
    }, task_id=TASK_ID, session_id="recovery-process", tool_call_id="recovery-read")
    value = json.loads(raw) if isinstance(raw, str) else raw
    _require(isinstance(value, dict), "recovery browser returned no object")
    return value


def _resume_child(root: Path, url: str, *, browser_read: Callable[[str], dict[str, Any]] = _browser_read) -> dict[str, Any]:
    store = MissionStore.open_default()
    original = store.reconstruct(MISSION_ID)
    _require(store.verify_projection(MISSION_ID), "mission projection differs from event log")
    _require(original.status.value == "running", "mission did not survive model process death")
    checkpoint = json.loads((root / "effect-applied.json").read_text(encoding="utf-8"))
    pending = [item for item in _browser_receipts(original) if item["effect_status"] == "pending"]
    _require(len(pending) == 1 and pending[0]["receipt_id"] == checkpoint["receipt_id"],
             "crash did not leave the exact pending browser receipt")
    _require(_state(url) == 1, "destination did not observe exactly one POST")

    flagged = MissionSupervisor(store).flag_preexisting_effects(started_at=datetime.now(UTC))
    _require(flagged == [MISSION_ID] and store.get(MISSION_ID).status.value == "needs_input",
             "restarted supervisor did not stop the unresolved mission")
    observed = browser_read(url)
    _require(observed.get("success") is True
             and '"submissions": 1' in str(observed.get("output", "")),
             "Nara browser did not re-read the destination after restart")
    _require(_state(url) == 1, "recovery duplicated the browser POST")

    receipts = ReceiptStore(store)
    receipts.settle(MISSION_ID, checkpoint["receipt_id"], EffectStatus.CONFIRMED,
        observed_result={"submissions": 1, "reconciled_after_restart": True},
        verification_method="new-process browser read plus independent server counter",
        verification_status=VerificationStatus.PASS,
        idempotency_key="model-browser-crash:reconciled")
    store.transition(MISSION_ID, "running", idempotency_key="model-browser-crash:resume")
    store.record_task_status(TASK_ID, "done", idempotency_key="model-browser-crash:task-done")
    evidence = root / "observed.json"
    evidence.write_text(json.dumps({"submissions": 1, "browser_output": observed["output"],
        "receipt_id": checkpoint["receipt_id"], "crashed_pid": checkpoint["worker_pid"],
        "recovery_pid": os.getpid()}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    artifacts = ArtifactStore(store, root / "artifacts")
    artifact = artifacts.put_file(MISSION_ID, evidence, producer_id="recovery-verifier",
                                  media_type="application/json")
    verifier = VerificationService(store, artifacts)
    verifier.record(Verification(verification_id="model-browser-crash:verification",
        mission_id=MISSION_ID, criterion=CRITERION, verifier_id="recovery-verifier",
        executor_id=SESSION_ID, status=VerificationStatus.PASS,
        evidence_artifact_ids=[artifact.artifact_id],
        method="independent server counter and new-process Nara browser observation",
        explanation="one POST persisted, pending receipt reconciled without re-submission"))
    store.transition(MISSION_ID, "verifying", idempotency_key="model-browser-crash:verifying")
    mission = store.transition(MISSION_ID, "completed", idempotency_key="model-browser-crash:completed")
    _require(not verifier.blockers(MISSION_ID) and store.verify_projection(MISSION_ID),
             "recovered mission did not verify")
    _require(_state(url) == 1, "browser POST was repeated after completion")
    return {"status": "passed", "mission_status": mission.status.value,
        "recovery_status": "needs_input", "independent_submissions": 1,
        "crashed_pid": checkpoint["worker_pid"], "recovery_pid": os.getpid(),
        "pending_receipt_id": checkpoint["receipt_id"],
        "receipt_status": receipts.get(MISSION_ID, checkpoint["receipt_id"]).effect_status.value,
        "artifact_id": artifact.artifact_id, "event_count": len(store.events(MISSION_ID))}


def run(root: Path) -> dict[str, Any]:
    import pm

    installed_chromium = pm.installed_package("chromium")
    _require(installed_chromium is not None and installed_chromium.binary is not None,
             "Nara Chromium must be installed before the isolated crash gate")
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    profile = root / "profile"
    profile.mkdir()
    (profile / "config.yaml").write_text(json.dumps({
        "browser": {"backend": "browser-use", "engine": "auto",
                    "executable_path": str(installed_chromium.binary)},
        "display": {"quiet": True},
    }), encoding="utf-8")
    state = {"submissions": 0}
    server = _server(state)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    env = {key: os.environ[key] for key in (
        "PATH", "LANG", "TZ", "TMPDIR", "USER", "LOGNAME", "SHELL", "HOME",
        "PLAYWRIGHT_BROWSERS_PATH",
        "NARA_CLOUD_PROBE_ENV_FILE") if key in os.environ}
    env.update({"NARA_HOME": str(profile),
                "PYTHONPATH": os.pathsep.join([str(REPO), os.environ.get("PYTHONPATH", "")]),
                "NARA_DISABLE_LAZY_INSTALLS": "1"})
    result: dict[str, Any] = {"status": "blocked", "profile_scope": "isolated_local_test",
                              "model_requested": "glm-5.3-flash:cloud", "server_model_attested": False}
    child = None
    try:
        with (root / "effect-worker.log").open("w", encoding="utf-8") as log:
            child = subprocess.Popen([sys.executable, "-m", "evals.mission_continuity.run_model_browser_crash",
                "--effect-child", str(root), url], cwd=REPO, env=env,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            checkpoint = root / "effect-applied.json"
            deadline = time.monotonic() + 180
            while not checkpoint.exists() and time.monotonic() < deadline:
                _require(child.poll() is None, "model worker exited before browser effect checkpoint")
                threading.Event().wait(0.1)
            _require(checkpoint.exists(), "model did not reach the browser effect checkpoint")
            _require(_state(url) == 1, "browser effect was not observed before process death")
            os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=10)
        _require(child.returncode == -signal.SIGKILL, "model process was not killed at the effect boundary")
        resumed = subprocess.run([sys.executable, "-m", "evals.mission_continuity.run_model_browser_crash",
            "--resume-child", str(root), url], cwd=REPO, env=env,
            capture_output=True, text=True, check=False, timeout=120)
        _require(resumed.returncode == 0, f"new-process recovery failed: {resumed.stderr[-1500:]}")
        result = json.loads(resumed.stdout)
        result.update(crash_point="after_browser_post_before_receipt_settlement",
                      crash_signal="SIGKILL", model_requested="glm-5.3-flash:cloud",
                      server_model_attested=False, profile_scope="isolated_local_test")
        _require(result["crashed_pid"] != result["recovery_pid"]
                 and result["independent_submissions"] == state["submissions"] == 1,
                 "process identity or independent POST count disagreed after recovery")
    except (OSError, RuntimeError, ValueError, TimeoutError, KeyError) as exc:
        result["status"] = "blocked"
        result["reason"] = str(exc)
        result["independent_submissions"] = state["submissions"]
    finally:
        if child is not None and child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=10)
        server.shutdown()
        server.server_close()
        (root / "result.json").write_text(json.dumps(result, ensure_ascii=False,
            indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--output", type=Path)
    modes.add_argument("--effect-child", nargs=2, metavar=("ROOT", "URL"))
    modes.add_argument("--resume-child", nargs=2, metavar=("ROOT", "URL"))
    args = parser.parse_args()
    if args.effect_child:
        _effect_child(Path(args.effect_child[0]), args.effect_child[1])
        return 1
    if args.resume_child:
        result = _resume_child(Path(args.resume_child[0]), args.resume_child[1])
        print(json.dumps(result, sort_keys=True))
        return 0
    result = run(args.output)
    print(json.dumps({key: result.get(key) for key in (
        "status", "crash_point", "crash_signal", "independent_submissions",
        "receipt_status", "mission_status", "reason")}, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
