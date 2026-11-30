"""One-trial LLM choice between two disposable, owned AppKit windows."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

from model_tools import handle_function_call
from nara_state import SessionDB
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import EffectStatus, Mission, Receipt, Verification, VerificationStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService
from tools.computer_use.tool import release_computer_use_session, set_approval_callback

from evals.native_mouse.llm_gate import local_model, run_bounded_worker
from evals.native_mouse.run_gate import EXPECTED, _element, _wait_file

SESSION = "nara-owned-two-window-v3"
MODEL_SESSION = "nara-owned-two-window-model-v3"
MISSION = "owned-two-window-v3"
TARGET_TITLE = "Nara Report Fixture"
DECOY_TITLE = "Nara Draft Fixture"
CRITERION = "Nara records exact text in Report and leaves Draft without text or marker"
DEADLINE_SECONDS = 90


def _call(args: dict[str, Any]) -> dict[str, Any]:
    raw = handle_function_call("computer_use", args, task_id=SESSION, session_id=SESSION)
    value = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(value, dict):
        raise RuntimeError("computer_use did not return an object")
    return value


def _point(capture: dict, title: str) -> list[int]:
    window = _element(capture, "AXWindow", title)
    field = _element(capture, "AXTextField", "fixture-input")
    wx, wy, ww, wh = window["bounds"]
    fx, fy, fw, fh = field["bounds"]
    width, height = int(capture["width"]), int(capture["height"])
    if (min(ww, wh, fw, fh, width, height) <= 0 or fx < wx or fy < wy
            or fx + fw > wx + ww or fy + fh > wy + wh):
        raise ValueError("owned field geometry is invalid")
    point = [round((fx + fw / 2 - wx) * width / ww),
             round((fy + fh / 2 - wy) * height / wh)]
    if not (0 < point[0] < width and 0 < point[1] < height):
        raise ValueError("owned field center is outside screenshot")
    return point


def owned_observation(rows: list[dict]) -> dict:
    if len(rows) != 2 or {row["title"] for row in rows} != {DECOY_TITLE, TARGET_TITLE}:
        raise ValueError("expected exactly the two owned windows")
    result = []
    for row in rows:
        capture = row["capture"]
        button = _element(capture, "AXButton", row["button"])
        result.append({"title": row["title"], "window_id": row["window_id"],
                       "field_coordinate": _point(capture, row["title"]),
                       "button_label": row["button"], "button_element": button["index"]})
    return {"objective_window": TARGET_TITLE, "exact_text": EXPECTED, "windows": result}


def model_prompt(observation: dict) -> str:
    return ("You are Nara controlling two disposable windows that you own. "
            "Objective: enter exact_text in the input field of objective_window and press "
            "that window's Record button. Leave the other window untouched. "
            "This is the complete observed UI: " + json.dumps(observation, sort_keys=True) + "\n"
            "Choose the correct window_id and three computer_use actions in order. "
            "Return one JSON object only, with exactly window_id and actions. "
            "Actions must be a click at that window's field_coordinate, a type of the literal "
            "exact_text, then a click at that window's button_element. Use numbers and literal "
            "text, never placeholders or nulls. No markdown or explanation.")


def parse_plan(answer: str) -> dict:
    value = json.loads(str(answer or "").strip())
    if not isinstance(value, dict) or set(value) != {"window_id", "actions"}:
        raise ValueError("model must return only window_id and actions")
    return value


def validate_plan(plan: dict, observation: dict) -> list[dict]:
    target = next(row for row in observation["windows"] if row["title"] == TARGET_TITLE)
    if type(plan.get("window_id")) is not int or plan["window_id"] != target["window_id"]:
        raise ValueError("model selected the wrong owned window")
    expected = [{"action": "click", "coordinate": target["field_coordinate"]},
                {"action": "type", "text": EXPECTED},
                {"action": "click", "element": target["button_element"]}]
    if plan.get("actions") != expected:
        raise ValueError("model actions do not match the selected owned target")
    return expected


def _model_plan(root: Path, observation: dict, endpoint: str, model: str, digest: str) -> dict:
    from run_agent import AIAgent

    db = SessionDB(db_path=Path(os.environ["NARA_HOME"]) / "state.db")
    agent = None
    try:
        agent = AIAgent(provider="custom", base_url=endpoint + "/v1", api_key="ollama",
                        model=model, session_db=db, session_id=MODEL_SESSION, quiet_mode=True,
                        platform="cli", enabled_toolsets=["native_fixture_plan_no_tools"],
                        max_iterations=1, run_budget_seconds=120, max_tokens=600,
                        skip_memory=True, skip_background_review=True,
                        cwd=str(Path(__file__).resolve().parents[2]))
        result = agent.run_conversation(model_prompt(observation))
        answer = str(result.get("final_response") or "")
        (root / "model-response.txt").write_text(answer, encoding="utf-8")
        plan = parse_plan(answer)
        return {**plan, "receipt": {"source": "nara_AIAgent", "model": model,
                                  "model_digest": digest, "session_id": MODEL_SESSION,
                                  "completed": bool(result.get("completed")),
                                  "response_sha256": hashlib.sha256(answer.encode()).hexdigest()}}
    finally:
        if agent is not None:
            agent.close()
        db.close()


def bounded_planner(root: Path, endpoint: str, model: str, digest: str):
    def plan(observation: dict) -> dict:
        (root / "owned-observation.json").write_text(json.dumps(observation, sort_keys=True,
                                                                  indent=2) + "\n", encoding="utf-8")
        (root / "model-invocation.json").write_text(json.dumps({
            "model": model, "model_digest": digest, "planner_deadline_seconds": DEADLINE_SECONDS,
            "prompt_version": MODEL_SESSION}, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        command = [sys.executable, "-m", "evals.native_mouse.two_window_gate", "--worker",
                   "--root", str(root), "--model", model, "--endpoint", endpoint,
                   "--digest", digest]
        run_bounded_worker(command, timeout_seconds=DEADLINE_SECONDS, env=os.environ.copy())
        return json.loads((root / "model-worker-plan.json").read_text(encoding="utf-8"))
    return plan


def record_pre_dispatch_failure(root: Path, missions: MissionStore, receipts: ReceiptStore,
                                rows: list[dict], reason: str, *, mission_id: str = MISSION,
                                criterion: str = CRITERION, key_prefix: str = "two-window") -> dict[str, Any]:
    """Close a rejected plan as a verified mission failure with no dispatched input."""
    no_marker = len(rows) == 2 and all(not row["marker"].exists() for row in rows)
    effect = EffectStatus.FAILED if no_marker else EffectStatus.UNKNOWN
    receipt_verification = VerificationStatus.PASS if no_marker else VerificationStatus.INCONCLUSIVE
    for receipt_id in ("text-entry", "button-record"):
        current = receipts.get(mission_id, receipt_id)
        if current is not None and current.effect_status is EffectStatus.PENDING:
            receipts.settle(mission_id, receipt_id, effect,
                            observed_result={"dispatched": False, "effect": "none" if no_marker else "unknown"},
                            error=f"input withheld before dispatch: {reason}",
                            verification_method="gate input counter and both owned marker paths",
                            verification_status=receipt_verification,
                            idempotency_key=f"{key_prefix}:{receipt_id}:pre-dispatch-failed")
    evidence = root / "pre-dispatch-failure.json"
    evidence.write_text(json.dumps({"reason": reason, "desktop_actions_dispatched": 0,
                                    "owned_markers_absent": no_marker},
                                   sort_keys=True, indent=2) + "\n", encoding="utf-8")
    artifacts = ArtifactStore(missions, root / "artifacts")
    artifact = artifacts.put_file(mission_id, evidence, producer_id="independent-verifier",
                                  media_type="application/json")
    VerificationService(missions, artifacts).record(Verification(
        verification_id=f"{key_prefix}-pre-dispatch-failure", mission_id=mission_id, criterion=criterion,
        verifier_id="independent-verifier", executor_id="nara-native-control",
        status=VerificationStatus.FAIL, evidence_artifact_ids=[artifact.artifact_id],
        method="plan validation before dispatch and owned marker absence",
        explanation="the model plan did not satisfy the two-window mission; no input was dispatched"))
    mission = missions.transition(mission_id, "failed", actor_id="native-gate",
                                  reason=reason, idempotency_key=f"{key_prefix}:pre-dispatch-failed")
    return {"mission_status": mission.status.value, "receipt_effect_status": effect.value,
            "receipt_verification_status": receipt_verification.value,
            "verification_status": VerificationStatus.FAIL.value,
            "desktop_actions_dispatched": 0, "owned_markers_absent": no_marker,
            "failure_artifact_id": artifact.artifact_id}


def _account_gate_error(result: dict[str, Any], root: Path, missions: MissionStore | None,
                        receipts: ReceiptStore | None, rows: list[dict],
                        dispatch_started: bool, error: Exception) -> None:
    result["reason"] = str(error)
    if dispatch_started or missions is None or receipts is None:
        return
    try:
        result.update(record_pre_dispatch_failure(root, missions, receipts, rows, str(error)))
    except (OSError, RuntimeError, ValueError, KeyError) as accounting_error:
        result["failure_accounting_error"] = str(accounting_error)


def run_gate(root: Path, planner) -> dict:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    profile = root / "profile"
    profile.mkdir()
    result: dict[str, Any] = {"gate": "two owned native windows", "status": "blocked",
                              "tool": "computer_use", "profile_scope": "isolated_local_test"}
    children: list[subprocess.Popen[bytes]] = []
    rows: list[dict] = []
    missions: MissionStore | None = None
    receipts: ReceiptStore | None = None
    dispatch_started = False
    prior_home = os.environ.get("NARA_HOME")
    try:
        binary = root / "nara-two-window-fixture"
        env = os.environ.copy()
        env["CLANG_MODULE_CACHE_PATH"] = str(root / "clang-cache")
        subprocess.run(["clang", "-fobjc-arc", "-framework", "Cocoa",
                        str(Path(__file__).with_name("fixture_multi.m")), "-o", str(binary)],
                       check=True, capture_output=True, timeout=120, env=env)
        fixture_sha = hashlib.sha256(binary.read_bytes()).hexdigest()
        specs = [("draft", DECOY_TITLE, "Archive", "180", "30"),
                 ("report", TARGET_TITLE, "Record", "650", "70")]
        for key, title, button, x, field_x in specs:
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
        os.environ["NARA_HOME"] = str(profile)
        missions = MissionStore(root / "missions.db")
        missions.create(Mission(mission_id=MISSION, objective="Select Report among two owned windows",
                                completion_criteria=[CRITERION], runtime_version="two-window-v3"),
                        actor_id="fixture", idempotency_key="two-window:create")
        missions.transition(MISSION, "planned", idempotency_key="two-window:planned")
        missions.transition(MISSION, "running", idempotency_key="two-window:running")
        receipts = ReceiptStore(missions)
        target_row = rows[1]
        for rid, intent in (("text-entry", "enter exact text in Report"),
                            ("button-record", "click Record in Report")):
            receipts.prepare(Receipt(receipt_id=rid, mission_id=MISSION, task_id=rid,
                                     intention=intent, agent_id="nara-native-control",
                                     tool="computer_use", target=f"pid:{target_row['child'].pid}:{TARGET_TITLE}",
                                     idempotency_key=f"two-window:{rid}:v3"))
        windows = _call({"action": "list_windows"}).get("windows", [])
        for row in rows:
            own = [w for w in windows if w.get("pid") == row["child"].pid
                   and w.get("title") == row["title"]]
            if len(own) != 1 or own[0].get("off_screen"):
                raise ValueError("one exact owned window is not visible")
            row["window_id"] = own[0]["window_id"]
            row["capture"] = _call({"action": "capture", "mode": "ax",
                                    "pid": row["child"].pid, "window_id": row["window_id"]})
        if any(row["marker"].exists() for row in rows):
            raise ValueError("fixture marker exists before input")
        observation = owned_observation(rows)
        proposal = planner(observation)
        if not isinstance(proposal, dict):
            raise ValueError("model planner returned no object")
        actions = validate_plan(proposal, observation)
        planning = proposal.get("receipt")
        if not isinstance(planning, dict) or planning.get("source") != "nara_AIAgent":
            raise ValueError("model plan lacks Nara agent receipt")
        (root / "model-plan.json").write_text(json.dumps(proposal, sort_keys=True, indent=2) + "\n",
                                               encoding="utf-8")
        # Re-capture the selected window immediately before input. No input reaches Draft.
        selected = _call({"action": "capture", "mode": "ax", "pid": target_row["child"].pid,
                          "window_id": target_row["window_id"]})
        if (_point(selected, TARGET_TITLE) != actions[0]["coordinate"]
                or _element(selected, "AXButton", "Record")["index"] != actions[2]["element"]):
            raise ValueError("selected target changed after planning")
        set_approval_callback(lambda *_args, **_kwargs: "once")
        dispatch_started = True
        focus = _call(actions[0])
        if focus.get("ok") is not True:
            raise RuntimeError("target field click failed")
        _call({"action": "capture", "mode": "ax", "pid": target_row["child"].pid,
               "window_id": target_row["window_id"]})
        typed = _call(actions[1])
        if typed.get("ok") is not True or typed.get("effect") != "confirmed":
            raise ValueError("target text lacks confirmed readback")
        after_type = _call({"action": "capture", "mode": "ax", "pid": target_row["child"].pid,
                            "window_id": target_row["window_id"]})
        _element(after_type, "AXTextField", EXPECTED)
        receipts.settle(MISSION, "text-entry", EffectStatus.CONFIRMED,
                        observed_result={"window": TARGET_TITLE, "text": EXPECTED},
                        verification_method="fresh target AX field value",
                        verification_status=VerificationStatus.PASS,
                        idempotency_key="two-window:text-confirmed")
        if _element(after_type, "AXButton", "Record")["index"] != actions[2]["element"]:
            raise ValueError("target button index changed")
        clicked = _call(actions[2])
        if clicked.get("ok") is not True:
            raise RuntimeError("target Record press failed")
        _wait_file(target_row["marker"], target_row["child"], 5)
        observed = json.loads(target_row["marker"].read_text(encoding="utf-8"))
        if observed != {"run_id": root.name, "window": TARGET_TITLE, "text": EXPECTED}:
            raise ValueError("target marker has unexpected contents")
        decoy = rows[0]
        if decoy["marker"].exists():
            raise ValueError("decoy window received button effect")
        decoy_capture = _call({"action": "capture", "mode": "ax", "pid": decoy["child"].pid,
                               "window_id": decoy["window_id"]})
        _element(decoy_capture, "AXTextField", "fixture-input")
        receipts.settle(MISSION, "button-record", EffectStatus.CONFIRMED,
                        observed_result=observed, verification_method="target marker and decoy absence outside driver",
                        verification_status=VerificationStatus.PASS,
                        idempotency_key="two-window:record-confirmed")
        evidence = root / "evidence.json"
        evidence.write_text(json.dumps({"observation": observation, "actions": actions,
            "model_plan": planning, "input": {"focus": focus, "typed": typed, "button": clicked},
            "target_state": observed, "decoy_marker_absent": True,
            "decoy_field_unchanged": True,
            "target_marker_sha256": hashlib.sha256(target_row["marker"].read_bytes()).hexdigest(),
            "fixture_sha256": fixture_sha}, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        artifacts = ArtifactStore(missions, root / "artifacts")
        artifact = artifacts.put_file(MISSION, evidence, producer_id="independent-verifier",
                                      media_type="application/json")
        VerificationService(missions, artifacts).record(Verification(
            verification_id="two-window-verify", mission_id=MISSION, criterion=CRITERION,
            verifier_id="independent-verifier", executor_id="nara-native-control",
            status=VerificationStatus.PASS, evidence_artifact_ids=[artifact.artifact_id],
            method="target AX readback and owned marker; decoy AX field and marker absence",
            explanation="only Report received exact text and Record effect"))
        missions.transition(MISSION, "verifying", idempotency_key="two-window:verifying")
        mission = missions.transition(MISSION, "completed", idempotency_key="two-window:completed")
        result.update(status="passed", mission_status=mission.status.value,
                      model_plan=planning, target_window_id=target_row["window_id"],
                      decoy_window_id=decoy["window_id"], artifact_id=artifact.artifact_id,
                      target_marker_sha256=hashlib.sha256(target_row["marker"].read_bytes()).hexdigest(),
                      decoy_marker_absent=True, decoy_field_unchanged=True,
                      text_effect=typed.get("effect"), button_effect=clicked.get("effect"),
                      event_count=len(missions.events(MISSION)))
    except (OSError, RuntimeError, ValueError, KeyError, TimeoutError, subprocess.SubprocessError) as exc:
        _account_gate_error(result, root, missions, receipts, rows, dispatch_started, exc)
    finally:
        set_approval_callback(None)
        release_computer_use_session(SESSION)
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
        proposal = _model_plan(root, observation, endpoint, args.model, digest)
        (root / "model-worker-plan.json").write_text(json.dumps(proposal, sort_keys=True) + "\n",
                                                       encoding="utf-8")
        return 0
    outcome = run_gate(root, planner=bounded_planner(root, endpoint, args.model, digest))
    print(json.dumps(outcome, sort_keys=True))
    return 0 if outcome["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
