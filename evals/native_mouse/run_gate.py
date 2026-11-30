"""Opt-in macOS native mouse and text gate using Nara's production computer_use tool."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from typing import Any, Callable

from model_tools import handle_function_call
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import EffectStatus, Mission, Receipt, Verification, VerificationStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService
from tools.computer_use.tool import release_computer_use_session, set_approval_callback

TITLE = "Nara Native Mouse Fixture"
APP = "nara-native-mouse-fixture"
SESSION = "nara-owned-native-mouse-v1"
MISSION = "owned-native-mouse-v1"
CRITERION = "Nara enters exact text and triggers one owned native button with independently observed effect"
EXPECTED = "nara-mouse-fixture-OK"


def _call(args: dict[str, Any]) -> dict[str, Any]:
    raw = handle_function_call("computer_use", args, task_id=SESSION, session_id=SESSION)
    result = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(result, dict):
        raise RuntimeError("computer_use did not return an object")
    return result


def _wait_file(path: Path, child: subprocess.Popen[bytes], timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return
        if child.poll() is not None:
            raise RuntimeError(f"owned fixture exited early: {child.returncode}")
        time.sleep(0.1)
    raise TimeoutError(f"owned fixture did not write {path.name}")


def _element(capture: dict[str, Any], role: str, label: str) -> dict[str, Any]:
    found = [e for e in capture.get("elements", []) if e.get("role") == role and e.get("label") == label]
    if len(found) != 1:
        raise ValueError(f"expected one owned {role} {label!r}, found {len(found)}")
    return found[0]


def _field_coordinate(capture: dict[str, Any], field: dict[str, Any]) -> list[int]:
    """Map desktop AX points into window-local Retina pixels required by this driver."""
    window = _element(capture, "AXWindow", TITLE)
    wx, wy, ww, wh = window["bounds"]
    fx, fy, fw, fh = field["bounds"]
    width, height = int(capture["width"]), int(capture["height"])
    if min(ww, wh, fw, fh, width, height) <= 0:
        raise ValueError("owned window or field has invalid dimensions")
    cx, cy = fx + fw / 2, fy + fh / 2
    if not (wx < cx < wx + ww and wy < cy < wy + wh):
        raise ValueError("owned field center lies outside window")
    point = [round((cx - wx) * width / ww), round((cy - wy) * height / wh)]
    if not (0 < point[0] < width and 0 < point[1] < height):
        raise ValueError("mapped field point lies outside screenshot")
    return point


def _observe_marker(path: Path, run_id: str) -> dict[str, str]:
    if not path.exists():
        raise ValueError("Nara reported button input without an independent fixture effect")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data != {"run_id": run_id, "text": EXPECTED}:
        raise ValueError("owned fixture wrote unexpected native state")
    return data


def validate_owned_plan(actions: object, capture: dict[str, Any],
                        field: dict[str, Any], button: dict[str, Any]) -> list[dict[str, Any]]:
    """Admit only a model plan that targets this exact owned field and button."""
    if not isinstance(actions, list) or len(actions) != 3 or any(not isinstance(a, dict) for a in actions):
        raise ValueError("native model plan requires exactly three actions")
    focus, typed, click = actions
    if (set(focus) != {"action", "coordinate"} or focus["action"] != "click"
            or not isinstance(focus["coordinate"], list) or len(focus["coordinate"]) != 2
            or any(type(value) is not int for value in focus["coordinate"])):
        raise ValueError("model must click one owned field coordinate")
    window = _element(capture, "AXWindow", TITLE)
    wx, wy, ww, wh = window["bounds"]
    fx, fy, fw, fh = field["bounds"]
    width, height = int(capture["width"]), int(capture["height"])
    x, y = focus["coordinate"]
    if (min(ww, wh, fw, fh, width, height) <= 0
            or not (wx <= fx and wy <= fy and fx + fw <= wx + ww and fy + fh <= wy + wh)
            or not ((fx - wx) * width / ww < x < (fx + fw - wx) * width / ww)
            or not ((fy - wy) * height / wh < y < (fy + fh - wy) * height / wh)):
        raise ValueError("model click is outside owned text field")
    if set(typed) != {"action", "text"} or typed != {"action": "type", "text": EXPECTED}:
        raise ValueError("model may type only the fixture phrase")
    if set(click) != {"action", "element"} or click != {"action": "click", "element": button["index"]}:
        raise ValueError("model must press only the owned Record button")
    return actions


def run_gate(root: Path, *, planner: Callable[[dict[str, Any]], dict[str, Any]] | None = None) -> dict[str, Any]:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    profile = root / "profile"
    profile.mkdir()
    binary, ready, observed = root / "nara-native-mouse-fixture", root / "ready", root / "observed.json"
    run_id = root.name
    result: dict[str, Any] = {"gate": "owned native mouse and text", "status": "blocked",
                              "profile_scope": "isolated_local_test", "tool": "computer_use"}
    prior_home = os.environ.get("NARA_HOME")
    child: subprocess.Popen[bytes] | None = None
    try:
        source = Path(__file__).with_name("fixture.m")
        compile_env = os.environ.copy()
        compile_env["CLANG_MODULE_CACHE_PATH"] = str(root / "clang-cache")
        subprocess.run(["clang", "-fobjc-arc", "-framework", "Cocoa", str(source), "-o", str(binary)],
                       env=compile_env, check=True, capture_output=True, timeout=120)
        fixture_sha = hashlib.sha256(binary.read_bytes()).hexdigest()
        env = os.environ.copy()
        env.update(NARA_FIXTURE_OUT=str(observed), NARA_FIXTURE_READY=str(ready),
                   NARA_FIXTURE_RUN_ID=run_id)
        child = subprocess.Popen([str(binary)], env=env, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        _wait_file(ready, child, 20)
        if int(ready.read_text().strip()) != child.pid:
            raise ValueError("owned fixture ready PID differs from launched child")
        os.environ["NARA_HOME"] = str(profile)
        missions = MissionStore(root / "missions.db")
        missions.create(Mission(mission_id=MISSION, objective="Control an owned AppKit fixture through Nara",
                                completion_criteria=[CRITERION], runtime_version="native-mouse-gate-v1"),
                        actor_id="fixture", idempotency_key="native-mouse:create")
        missions.transition(MISSION, "planned", idempotency_key="native-mouse:planned")
        missions.transition(MISSION, "running", idempotency_key="native-mouse:running")
        receipts = ReceiptStore(missions)
        for rid, intent in (("text-entry", "enter exact text in owned fixture"),
                            ("button-record", "click Record in owned fixture")):
            receipts.prepare(Receipt(receipt_id=rid, mission_id=MISSION, task_id=rid,
                                     intention=intent, agent_id="nara-native-control",
                                     tool="computer_use", target=f"pid:{child.pid}:{TITLE}",
                                     idempotency_key=f"native-mouse:{rid}:v1"))
        windows = _call({"action": "list_windows"}).get("windows", [])
        own = [w for w in windows if w.get("pid") == child.pid and w.get("title") == TITLE]
        if len(own) != 1 or own[0].get("off_screen"):
            raise RuntimeError("exact owned native window is not visible")
        window_id = own[0]["window_id"]
        capture = _call({"action": "capture", "mode": "ax", "pid": child.pid,
                         "window_id": window_id})
        field = _element(capture, "AXTextField", "fixture-input")
        button = _element(capture, "AXButton", "Record")
        if observed.exists():
            raise ValueError("fixture effect exists before input")
        fallback = field.get("coordinate_fallback")
        if fallback != _field_coordinate(capture, field):
            raise ValueError("Nara capture did not provide the exact owned field pixel fallback")
        if planner is None:
            actions = [{"action": "click", "coordinate": fallback},
                       {"action": "type", "text": EXPECTED},
                       {"action": "click", "element": button["index"]}]
            planning = None
        else:
            proposal = planner(capture)
            if not isinstance(proposal, dict):
                raise ValueError("model planner did not return an object")
            actions = validate_owned_plan(proposal.get("actions"), capture, field, button)
            planning = proposal.get("receipt")
            if not isinstance(planning, dict) or planning.get("source") != "nara_AIAgent":
                raise ValueError("model plan lacks Nara agent receipt")
            (root / "model-plan.json").write_text(json.dumps(proposal, ensure_ascii=False, sort_keys=True,
                                                               indent=2) + "\n", encoding="utf-8")
        set_approval_callback(lambda *_args, **_kwargs: "once")
        # The driver's AXPress on a text field may fail; pixel input uses the mapped field center.
        point = actions[0]["coordinate"]
        focus = _call(actions[0])
        if focus.get("ok") is not True:
            raise RuntimeError(f"owned field click failed: {focus.get('message')}")
        refreshed = _call({"action": "capture", "mode": "ax", "pid": child.pid,
                           "window_id": window_id})
        if _element(refreshed, "AXButton", "Record")["index"] != button["index"]:
            raise ValueError("owned button index changed after field click")
        typed = _call(actions[1])
        if typed.get("ok") is not True or typed.get("effect") != "confirmed":
            raise ValueError("Nara text input lacks confirmed value readback")
        after_type = _call({"action": "capture", "mode": "ax", "pid": child.pid,
                            "window_id": window_id})
        _element(after_type, "AXTextField", EXPECTED)
        receipts.settle(MISSION, "text-entry", EffectStatus.CONFIRMED,
                        observed_result={"text": EXPECTED},
                        verification_method="fresh AX field value after Nara input",
                        verification_status=VerificationStatus.PASS,
                        idempotency_key="native-mouse:text-confirmed")
        button = _element(after_type, "AXButton", "Record")
        if button["index"] != actions[2]["element"]:
            raise ValueError("owned button index changed before model click")
        clicked = _call(actions[2])
        if clicked.get("ok") is not True:
            raise RuntimeError(f"owned button AXPress failed: {clicked.get('message')}")
        _wait_file(observed, child, 5)
        state = _observe_marker(observed, run_id)
        receipts.settle(MISSION, "button-record", EffectStatus.CONFIRMED,
                        observed_result=state, verification_method="owned app file read outside cua-driver",
                        verification_status=VerificationStatus.PASS,
                        idempotency_key="native-mouse:button-confirmed")
        evidence = root / "evidence.json"
        evidence.write_text(json.dumps({"run_id": run_id, "fixture_sha256": fixture_sha,
            "capture": {"window_title": capture.get("window_title"), "width": capture.get("width"),
                        "height": capture.get("height"), "window_id": window_id},
            "field_coordinate": point,
            "model_plan": planning,
            "actions": actions,
            "input": {"focus": focus, "typed": typed, "button": clicked},
            "independent_state": state,
            "independent_sha256": hashlib.sha256(observed.read_bytes()).hexdigest()},
            sort_keys=True, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        artifacts = ArtifactStore(missions, root / "artifacts")
        artifact = artifacts.put_file(MISSION, evidence, producer_id="independent-verifier",
                                      media_type="application/json")
        VerificationService(missions, artifacts).record(Verification(
            verification_id="native-mouse-verify", mission_id=MISSION, criterion=CRITERION,
            verifier_id="independent-verifier", executor_id="nara-native-control",
            status=VerificationStatus.PASS, evidence_artifact_ids=[artifact.artifact_id],
            method="AX readback plus owned AppKit button marker outside driver",
            explanation="exact text persisted only after Nara clicked the owned native Record button"))
        missions.transition(MISSION, "verifying", idempotency_key="native-mouse:verifying")
        mission = missions.transition(MISSION, "completed", idempotency_key="native-mouse:completed")
        result.update(status="passed", mission_status=mission.status.value, fixture_sha256=fixture_sha,
                      marker_sha256=hashlib.sha256(observed.read_bytes()).hexdigest(),
                      event_count=len(missions.events(MISSION)), artifact_id=artifact.artifact_id,
                      window_id=window_id, field_coordinate=point,
                      text_effect=typed.get("effect"), button_effect=clicked.get("effect"),
                      model_plan=planning)
    except (OSError, RuntimeError, ValueError, KeyError, TimeoutError, subprocess.SubprocessError) as exc:
        result["reason"] = str(exc)
    finally:
        set_approval_callback(None)
        release_computer_use_session(SESSION)
        if child is not None:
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
        (root / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False,
                                                      sort_keys=True) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args()
    result = run_gate(args.root)
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
