"""LLM selects one owned window; fresh AX drives deterministic native actions."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

from nara_state import SessionDB
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import EffectStatus, Mission, Receipt, Verification, VerificationStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService
from tools.computer_use.tool import release_computer_use_session, set_approval_callback

from evals.native_mouse import two_window_gate as owned
from evals.native_mouse.llm_gate import local_model, run_bounded_worker
from evals.native_mouse.run_gate import EXPECTED, _element, _wait_file

MISSION = "owned-semantic-window-v4"
MODEL_SESSION = "nara-owned-semantic-window-model-v4"
CRITERION = "Nara selects Report, records exact text there, and leaves Draft unchanged"
DEADLINE_SECONDS = 90


def selection_observation(rows: list[dict]) -> dict:
    observed = owned.owned_observation(rows)
    return {"objective": "Enter exact text in Report and press Record; leave Draft untouched",
            "windows": [{"title": row["title"], "window_id": row["window_id"],
                         "button_label": row["button_label"]} for row in observed["windows"]]}


def model_prompt(observation: dict) -> str:
    return ("You are Nara. You can choose one of two disposable windows that you own. "
            "Select only the window needed for the objective; an executor will inspect its "
            "fresh accessibility tree and perform the input. Do not plan actions. "
            "Observed windows and objective: " + json.dumps(observation, sort_keys=True) + "\n"
            "Return ONLY a JSON object with one key, window_id, whose value is the integer "
            "ID of the Report window. No markdown, explanation, action list, or other key.")


def parse_selection(answer: str) -> int:
    value = json.loads(str(answer or "").strip())
    if not isinstance(value, dict) or set(value) != {"window_id"} or type(value["window_id"]) is not int:
        raise ValueError("model must return only an integer window_id")
    return value["window_id"]


def validate_selection(proposal: object, target_window_id: int,
                       *, expected_source: str = "nara_AIAgent") -> dict:
    if not isinstance(proposal, dict) or type(proposal.get("window_id")) is not int:
        raise ValueError("model selection is not an integer window ID")
    if proposal["window_id"] != target_window_id:
        raise ValueError("model selected the wrong owned window")
    receipt = proposal.get("receipt")
    if not isinstance(receipt, dict) or receipt.get("source") != expected_source:
        raise ValueError("model selection lacks Nara agent receipt")
    return receipt


def _model_select(root: Path, observation: dict, endpoint: str, model: str, digest: str) -> dict:
    from run_agent import AIAgent

    db = SessionDB(db_path=Path(os.environ["NARA_HOME"]) / "state.db")
    agent = None
    try:
        agent = AIAgent(provider="custom", base_url=endpoint + "/v1", api_key="ollama",
                        model=model, session_db=db, session_id=MODEL_SESSION, quiet_mode=True,
                        platform="cli", enabled_toolsets=["native_fixture_plan_no_tools"],
                        max_iterations=1, run_budget_seconds=120, max_tokens=300,
                        skip_memory=True, skip_background_review=True,
                        cwd=str(Path(__file__).resolve().parents[2]))
        result = agent.run_conversation(model_prompt(observation))
        answer = str(result.get("final_response") or "")
        (root / "model-response.txt").write_text(answer, encoding="utf-8")
        return {"window_id": parse_selection(answer), "receipt": {
            "source": "nara_AIAgent", "model": model, "model_digest": digest,
            "session_id": MODEL_SESSION, "completed": bool(result.get("completed")),
            "response_sha256": hashlib.sha256(answer.encode()).hexdigest()}}
    finally:
        if agent is not None:
            agent.close()
        db.close()


def bounded_selector(root: Path, endpoint: str, model: str, digest: str):
    def select(observation: dict) -> dict:
        (root / "owned-observation.json").write_text(json.dumps(observation, sort_keys=True,
                                                                  indent=2) + "\n", encoding="utf-8")
        (root / "model-invocation.json").write_text(json.dumps({
            "model": model, "model_digest": digest, "planner_deadline_seconds": DEADLINE_SECONDS,
            "prompt_version": MODEL_SESSION}, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        command = [sys.executable, "-m", "evals.native_mouse.semantic_window_gate", "--worker",
                   "--root", str(root), "--model", model, "--endpoint", endpoint,
                   "--digest", digest]
        run_bounded_worker(command, timeout_seconds=DEADLINE_SECONDS, env=os.environ.copy())
        return json.loads((root / "model-worker-selection.json").read_text(encoding="utf-8"))
    return select


def _launch_fixtures(root: Path, children: list[subprocess.Popen[bytes]]) -> tuple[str, list[dict]]:
    binary = root / "nara-semantic-window-fixture"
    env = os.environ.copy()
    env["CLANG_MODULE_CACHE_PATH"] = str(root / "clang-cache")
    subprocess.run(["clang", "-fobjc-arc", "-framework", "Cocoa",
                    str(Path(__file__).with_name("fixture_multi.m")), "-o", str(binary)],
                   check=True, capture_output=True, timeout=120, env=env)
    fixture_sha = hashlib.sha256(binary.read_bytes()).hexdigest()
    rows = []
    for key, title, button, x, field_x in (
        ("draft", owned.DECOY_TITLE, "Archive", "180", "30"),
        ("report", owned.TARGET_TITLE, "Record", "650", "70"),
    ):
        ready, marker = root / f"{key}.ready", root / f"{key}.observed.json"
        child_env = os.environ.copy()
        child_env.update(NARA_FIXTURE_TITLE=title, NARA_FIXTURE_BUTTON=button,
                         NARA_FIXTURE_X=x, NARA_FIXTURE_FIELD_X=field_x,
                         NARA_FIXTURE_READY=str(ready), NARA_FIXTURE_OUT=str(marker),
                         NARA_FIXTURE_RUN_ID=root.name)
        child = subprocess.Popen([str(binary)], env=child_env, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        children.append(child)
        _wait_file(ready, child, 20)
        if int(ready.read_text().strip()) != child.pid:
            raise ValueError("owned fixture PID mismatch")
        rows.append({"key": key, "title": title, "button": button, "child": child,
                     "marker": marker})
    return fixture_sha, rows


def _observe_windows(rows: list[dict]) -> dict:
    windows = owned._call({"action": "list_windows"}).get("windows", [])
    for row in rows:
        own = [w for w in windows if w.get("pid") == row["child"].pid
               and w.get("title") == row["title"]]
        if len(own) != 1 or own[0].get("off_screen"):
            raise ValueError("one exact owned window is not visible")
        row["window_id"] = own[0]["window_id"]
        row["capture"] = owned._call({"action": "capture", "mode": "ax",
                                      "pid": row["child"].pid, "window_id": row["window_id"]})
    if any(row["marker"].exists() for row in rows):
        raise ValueError("fixture marker exists before input")
    return selection_observation(rows)


def _prepare_mission(root: Path, target: dict) -> tuple[MissionStore, ReceiptStore]:
    missions = MissionStore(root / "missions.db")
    missions.create(Mission(mission_id=MISSION, objective="Select Report among two owned windows",
                            completion_criteria=[CRITERION], runtime_version="semantic-window-v4"),
                    actor_id="fixture", idempotency_key="semantic-window:create")
    missions.transition(MISSION, "planned", idempotency_key="semantic-window:planned")
    missions.transition(MISSION, "running", idempotency_key="semantic-window:running")
    receipts = ReceiptStore(missions)
    for rid, intent in (("text-entry", "enter exact text in Report"),
                        ("button-record", "click Record in Report")):
        receipts.prepare(Receipt(receipt_id=rid, mission_id=MISSION, task_id=rid,
                                 intention=intent, agent_id="nara-native-control",
                                 tool="computer_use", target=f"pid:{target['child'].pid}:{owned.TARGET_TITLE}",
                                 idempotency_key=f"semantic-window:{rid}:v4"))
    return missions, receipts


def _execute_target(root: Path, rows: list[dict], receipts: ReceiptStore,
                    dispatch: dict[str, bool], fresh_capture=None) -> dict:
    target, decoy = rows[1], rows[0]
    # The executor resolves field and button from a fresh capture after model selection.
    fresh = (fresh_capture(target) if fresh_capture is not None else
             owned._call({"action": "capture", "mode": "ax", "pid": target["child"].pid,
                          "window_id": target["window_id"]}))
    point = owned._point(fresh, owned.TARGET_TITLE)
    button = _element(fresh, "AXButton", "Record")
    actions = [{"action": "click", "coordinate": point},
               {"action": "type", "text": EXPECTED},
               {"action": "click", "element": button["index"]}]
    set_approval_callback(lambda *_args, **_kwargs: "once")
    dispatch["started"] = True
    focus = owned._call(actions[0])
    if focus.get("ok") is not True:
        raise RuntimeError("target field click failed")
    owned._call({"action": "capture", "mode": "ax", "pid": target["child"].pid,
                 "window_id": target["window_id"]})
    typed = owned._call(actions[1])
    if typed.get("ok") is not True or typed.get("effect") != "confirmed":
        raise ValueError("target text lacks confirmed readback")
    after_type = owned._call({"action": "capture", "mode": "ax", "pid": target["child"].pid,
                              "window_id": target["window_id"]})
    _element(after_type, "AXTextField", EXPECTED)
    receipts.settle(MISSION, "text-entry", EffectStatus.CONFIRMED,
                    observed_result={"window": owned.TARGET_TITLE, "text": EXPECTED},
                    verification_method="fresh target AX field value",
                    verification_status=VerificationStatus.PASS,
                    idempotency_key="semantic-window:text-confirmed")
    if _element(after_type, "AXButton", "Record")["index"] != actions[2]["element"]:
        raise ValueError("target button index changed")
    clicked = owned._call(actions[2])
    if clicked.get("ok") is not True:
        raise RuntimeError("target Record press failed")
    _wait_file(target["marker"], target["child"], 5)
    observed = json.loads(target["marker"].read_text(encoding="utf-8"))
    if observed != {"run_id": root.name, "window": owned.TARGET_TITLE, "text": EXPECTED}:
        raise ValueError("target marker has unexpected contents")
    if decoy["marker"].exists():
        raise ValueError("decoy window received button effect")
    decoy_capture = owned._call({"action": "capture", "mode": "ax", "pid": decoy["child"].pid,
                                 "window_id": decoy["window_id"]})
    _element(decoy_capture, "AXTextField", "fixture-input")
    receipts.settle(MISSION, "button-record", EffectStatus.CONFIRMED,
                    observed_result=observed, verification_method="target marker and decoy absence outside driver",
                    verification_status=VerificationStatus.PASS,
                    idempotency_key="semantic-window:record-confirmed")
    return {"actions": actions, "input": {"focus": focus, "typed": typed, "button": clicked},
            "target_state": observed, "target_marker_sha256": hashlib.sha256(target["marker"].read_bytes()).hexdigest(),
            "decoy_marker_absent": True, "decoy_field_unchanged": True}


def _finish_success(root: Path, missions: MissionStore, evidence: dict,
                    selection: dict, fixture_sha: str, rows: list[dict]) -> dict:
    path = root / "evidence.json"
    path.write_text(json.dumps({**evidence, "model_selection": selection,
                                "fixture_sha256": fixture_sha}, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8")
    artifacts = ArtifactStore(missions, root / "artifacts")
    artifact = artifacts.put_file(MISSION, path, producer_id="independent-verifier",
                                  media_type="application/json")
    VerificationService(missions, artifacts).record(Verification(
        verification_id="semantic-window-verify", mission_id=MISSION, criterion=CRITERION,
        verifier_id="independent-verifier", executor_id="nara-native-control",
        status=VerificationStatus.PASS, evidence_artifact_ids=[artifact.artifact_id],
        method="fresh target AX, owned target marker, decoy AX and marker absence",
        explanation="the selected Report received the exact text and Record effect; Draft stayed unchanged"))
    missions.transition(MISSION, "verifying", idempotency_key="semantic-window:verifying")
    mission = missions.transition(MISSION, "completed", idempotency_key="semantic-window:completed")
    return {"status": "passed", "mission_status": mission.status.value,
            "artifact_id": artifact.artifact_id, "model_selection": selection,
            "target_window_id": rows[1]["window_id"], "decoy_window_id": rows[0]["window_id"],
            "target_marker_sha256": evidence["target_marker_sha256"],
            "decoy_marker_absent": True, "decoy_field_unchanged": True,
            "text_effect": evidence["input"]["typed"].get("effect"),
            "button_effect": evidence["input"]["button"].get("effect"),
            "event_count": len(missions.events(MISSION))}


def run_gate(root: Path, selector, *, expected_source: str = "nara_AIAgent", fresh_capture=None) -> dict:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    (root / "profile").mkdir()
    result: dict[str, Any] = {"gate": "semantic choice between two owned windows",
                              "status": "blocked", "tool": "computer_use",
                              "profile_scope": "isolated_local_test"}
    children: list[subprocess.Popen[bytes]] = []
    rows: list[dict] = []
    missions: MissionStore | None = None
    receipts: ReceiptStore | None = None
    dispatch = {"started": False}
    prior_home = os.environ.get("NARA_HOME")
    try:
        fixture_sha, rows = _launch_fixtures(root, children)
        os.environ["NARA_HOME"] = str(root / "profile")
        missions, receipts = _prepare_mission(root, rows[1])
        observation = _observe_windows(rows)
        proposal = selector(observation)
        selection = validate_selection(proposal, rows[1]["window_id"], expected_source=expected_source)
        (root / "model-selection.json").write_text(json.dumps(proposal, sort_keys=True, indent=2) + "\n",
                                                   encoding="utf-8")
        evidence = _execute_target(root, rows, receipts, dispatch, fresh_capture=fresh_capture)
        result.update(_finish_success(root, missions, evidence, selection, fixture_sha, rows))
    except (OSError, RuntimeError, ValueError, KeyError, TimeoutError, subprocess.SubprocessError) as exc:
        result["reason"] = str(exc)
        if not dispatch["started"] and missions is not None and receipts is not None:
            try:
                result.update(owned.record_pre_dispatch_failure(
                    root, missions, receipts, rows, str(exc), mission_id=MISSION,
                    criterion=CRITERION, key_prefix="semantic-window"))
            except (OSError, RuntimeError, ValueError, KeyError) as accounting_error:
                result["failure_accounting_error"] = str(accounting_error)
    finally:
        set_approval_callback(None)
        release_computer_use_session(owned.SESSION)
        for child in children:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
        if prior_home is None:
            os.environ.pop("NARA_HOME", None)
        else:
            os.environ["NARA_HOME"] = prior_home
        (root / "result.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n",
                                          encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--model", default="qwen3.5:4b")
    parser.add_argument("--endpoint", default="http://127.0.0.1:11434")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--digest", help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.root.resolve()
    endpoint, digest = local_model(args.endpoint, args.model)
    if args.worker:
        if digest != args.digest:
            raise ValueError("local model digest changed")
        observation = json.loads((root / "owned-observation.json").read_text(encoding="utf-8"))
        proposal = _model_select(root, observation, endpoint, args.model, digest)
        (root / "model-worker-selection.json").write_text(json.dumps(proposal, sort_keys=True) + "\n",
                                                          encoding="utf-8")
        return 0
    outcome = run_gate(root, bounded_selector(root, endpoint, args.model, digest))
    print(json.dumps(outcome, sort_keys=True))
    return 0 if outcome["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
