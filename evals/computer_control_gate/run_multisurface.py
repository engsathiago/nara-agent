"""Verify terminal, browser and native AX actions in one owned local mission."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import threading
from typing import Any

from evals.computer_control_gate.run_gate import HTML, _restart_browser, _server, _state
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import EffectStatus, Mission, Receipt, Verification, VerificationStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService


MISSION_ID = "owned-multisurface-control-v1"
EXECUTOR = "nara-owned-multisurface"
CRITERION = "Verify the terminal hash, one browser POST, and one native AppKit effect in order"
DEFAULT_DRIVER = Path("/Applications/CuaDriver.app/Contents/MacOS/cua-driver")
GATE_ERRORS = (OSError, RuntimeError, ValueError, TypeError, KeyError, subprocess.SubprocessError)


def _live_call(name: str, args: dict[str, Any], mission_id: str) -> dict[str, Any]:
    from model_tools import handle_function_call

    raw = handle_function_call(name, args, task_id=mission_id, session_id=mission_id)
    result = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(result, dict):
        raise RuntimeError(f"{name} did not return a JSON object")
    return result


@contextmanager
def _appkit_fixture(root: Path, driver: Path):
    from evals.computer_use_ax_gate import run_gate as ax
    from tools.computer_use.tool import release_computer_use_session, set_approval_callback

    if not driver.is_file() or not os.access(driver, os.X_OK):
        raise RuntimeError(f"CuaDriver executable unavailable: {driver}")
    binary = root / "nara-cua-owned-fixture"
    clicked = root / "clicked"
    ready = root / "ready"
    compile_env = {**os.environ, "CLANG_MODULE_CACHE_PATH": str(root / "clang-cache")}
    subprocess.run(
        ["swiftc", str(Path(ax.__file__).with_name("fixture.swift")), "-o", str(binary)],
        check=True, env=compile_env, capture_output=True, text=True, timeout=120,
    )
    with (root / "appkit-stderr.log").open("w", encoding="utf-8") as stderr:
        process = subprocess.Popen(
            [str(binary), str(clicked), str(ready)],
            stdout=subprocess.DEVNULL, stderr=stderr, start_new_session=True,
        )
    previous_driver = os.environ.get("NARA_CUA_DRIVER_CMD")
    os.environ["NARA_CUA_DRIVER_CMD"] = str(driver)
    try:
        ax._wait_for(ready, process, 20)

        def press(call, element):
            # This callback is installed only after the owned window and exact AX button are found.
            set_approval_callback(lambda *_args, **_kwargs: "once")
            try:
                action = call("computer_use", {"action": "click", "element": element})
            finally:
                set_approval_callback(None)
            if action.get("ok") is True and not clicked.exists():
                try:
                    ax._wait_for(clicked, process, 5)
                except TimeoutError:
                    pass  # The independent verifier below records the absent marker.
            return action

        yield process.pid, clicked, press
    finally:
        try:
            release_computer_use_session(MISSION_ID)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            _restore_env("NARA_CUA_DRIVER_CMD", previous_driver)


def _restore_env(name: str, value: str | None) -> None:
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


def _terminal(root, call, observed):
    html_path = root / "page.html"
    expected_sha = hashlib.sha256(html_path.read_bytes()).hexdigest()
    terminal = call("terminal", {
        "command": "python -c \"import hashlib; print(hashlib.sha256(open('page.html','rb').read()).hexdigest())\"",
        "workdir": str(root), "timeout": 20,
    })
    observed["fixture_sha256"] = expected_sha
    if terminal.get("exit_code") != 0 or terminal.get("output", "").strip() != expected_sha:
        raise RuntimeError("Nara terminal did not hash the exact owned fixture")


def _browser(url, call, observed, restart_browser):
    if _state(url) != 0:
        raise RuntimeError("owned server already has a submission")
    try:
        submit = call("browser_exec", {
            "code": (f"# Submitting the owned form\nnew_tab({url!r})\nwait_for_load()\n"
                     "js(\"document.querySelector('#commit').click()\")\n"
                     "wait_for_load()\nprint(js(\"document.body.innerText\"))"),
            "session": MISSION_ID, "timeout_s": 90,
        })
    finally:
        observed["submissions"] = _state(url)
    if observed["submissions"] != 1:
        raise RuntimeError("expected exactly one independently observed POST")
    if submit.get("success") is not True or "nara-owned-commit:1" not in submit.get("output", ""):
        raise RuntimeError("Nara browser did not report the owned form submission")
    restart_browser()
    resumed = call("browser_exec", {
        "code": (f"# Checking the owned page after restart\nnew_tab({(url + 'state')!r})\n"
                 "wait_for_load()\nprint(js(\"document.body.innerText\"))"),
        "session": MISSION_ID, "timeout_s": 90,
    })
    observed["submissions_after_restart"] = _state(url)
    if (resumed.get("success") is not True or '"submissions": 1' not in resumed.get("output", "")
            or observed["submissions_after_restart"] != 1):
        raise RuntimeError("browser restart did not recover exactly one owned submission")


def _owned_capture(call, target, title):
    capture = call("computer_use", {"action": "capture", "mode": "ax", **target})
    if (capture.get("error") or capture.get("mode") != "ax"
            or capture.get("window_title") != title or not capture.get("elements")):
        raise RuntimeError(f"owned AppKit AX capture unavailable: {capture.get('error') or 'missing window or elements'}")
    return capture["elements"]


def _desktop(call, observed, fixture):
    from evals.computer_use_ax_gate import run_gate as ax

    with fixture as (pid, clicked, press):
        observed["fixture_pid"] = pid
        try:
            listing = call("computer_use", {"action": "list_windows"})
            if listing.get("error"):
                raise RuntimeError(f"could not list owned AppKit window: {listing['error']}")
            windows = [window for window in listing.get("windows", [])
                       if window.get("pid") == pid and window.get("title") == ax.TITLE]
            # Keep the owned matches in evidence without retaining any unrelated app titles.
            listing["windows"] = windows
            if len(windows) != 1 or not windows[0].get("window_id"):
                raise RuntimeError("owned AppKit window not uniquely observable")
            target = {"pid": pid, "window_id": windows[0]["window_id"]}
            observed["window_id"] = target["window_id"]
            before = _owned_capture(call, target, ax.TITLE)
            buttons = [item["index"] for item in before
                       if item.get("role") == "AXButton" and item.get("label") == ax.BUTTON]
            if len(buttons) != 1 or type(buttons[0]) is not int:
                raise RuntimeError("owned AppKit button not uniquely observable")
            if clicked.exists() or any(item.get("label") == "CLICKED" for item in before):
                raise RuntimeError("owned AppKit fixture already shows the effect before click")
            observed["element"] = buttons[0]
            action = press(call, buttons[0])
            observed["independent_state"] = ax.verify_observed_state(action, clicked)
            after = _owned_capture(call, target, ax.TITLE)
            # CuaDriver exposes the AppKit button but not this fixture's text field.
            # The marker is written by the app's button handler and is the independent
            # effect proof; the second AX read checks that the same window remains live.
            observed["ax_recapture_shows_state"] = any(
                item.get("label") == "CLICKED" for item in after)
        finally:
            observed["marker_present"] = clicked.exists()


def _step(receipts, receipt_id, tool, target, method, action, effects):
    observed: dict[str, Any] = effects.setdefault(receipt_id, {})
    receipts.prepare(Receipt(receipt_id=receipt_id, mission_id=MISSION_ID, task_id=MISSION_ID,
        intention=f"verify {tool} on owned fixture",
        agent_id=EXECUTOR, tool=tool, target=target, idempotency_key=f"{receipt_id}:intent"))
    try:
        action(observed)
    except GATE_ERRORS as exc:
        effect_uncertain = (
            (tool == "browser_exec" and observed.get("submissions", 0) != 0)
            or (tool == "computer_use" and observed.get("marker_present", False))
        )
        receipts.settle(MISSION_ID, receipt_id, EffectStatus.UNKNOWN if effect_uncertain else EffectStatus.FAILED,
            error=str(exc), observed_result=observed, verification_method=method,
            verification_status=VerificationStatus.INCONCLUSIVE if effect_uncertain else VerificationStatus.FAIL,
            idempotency_key=f"{receipt_id}:blocked")
        raise
    receipts.settle(MISSION_ID, receipt_id, EffectStatus.CONFIRMED,
        observed_result=observed, verification_method=method, verification_status=VerificationStatus.PASS,
        idempotency_key=f"{receipt_id}:confirmed")


def run_gate(root: Path, driver: Path = DEFAULT_DRIVER, *, tool_call=_live_call,
             restart_browser=_restart_browser, fixture_factory=_appkit_fixture) -> dict[str, Any]:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    profile = root / "profile"
    profile.mkdir()
    (profile / "config.yaml").write_text(json.dumps({
        "browser": {"backend": "browser-use", "engine": "auto"},
        "display": {"quiet": True},
    }), encoding="utf-8")
    (root / "page.html").write_text(HTML, encoding="utf-8")
    state = {"submissions": 0}
    server = _server(state)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    previous_home = os.environ.get("NARA_HOME")
    os.environ["NARA_HOME"] = str(profile)
    calls: list[dict[str, Any]] = []
    effects: dict[str, Any] = {}
    result: dict[str, Any] = {
        "schema_version": 1, "gate": "owned Nara terminal/browser/AppKit control",
        "status": "blocked", "mission_id": MISSION_ID, "profile_scope": "isolated_local_test",
        "effects": effects,
    }
    missions = MissionStore(root / "missions.db")
    receipts = ReceiptStore(missions)

    def call(name, args):
        record = {"tool": name, "args": args}
        calls.append(record)
        try:
            response = tool_call(name, args, MISSION_ID)
            record["result"] = response
            if name == "computer_use":
                from evals.computer_use_ax_gate import run_gate as ax
                if args.get("action") == "list_windows":
                    owned_pid = effects.get("desktop-click", {}).get("fixture_pid")
                    record["result"] = {"windows": [
                        window for window in response.get("windows", [])
                        if window.get("pid") == owned_pid and window.get("title") == ax.TITLE
                    ]}
                elif args.get("action") == "capture":
                    record["result"] = {
                        key: response[key] for key in ("mode", "window_title", "error") if key in response
                    }
                    record["result"]["elements"] = [
                        {key: item[key] for key in ("index", "role", "label") if key in item}
                        for item in response.get("elements", [])
                        if ((item.get("role") == "AXWindow" and item.get("label") == ax.TITLE)
                            or (item.get("role") == "AXButton" and item.get("label") == ax.BUTTON)
                            or item.get("label") in ("PENDING", "CLICKED"))
                    ]
        except GATE_ERRORS as exc:
            record["error"] = str(exc)
            raise
        return response

    try:
        missions.create(Mission(mission_id=MISSION_ID, objective=CRITERION,
            completion_criteria=[CRITERION], runtime_version="multisurface-control-gate-v1"),
            actor_id="fixture", idempotency_key="multisurface:create")
        missions.transition(MISSION_ID, "planned", idempotency_key="multisurface:planned")
        missions.transition(MISSION_ID, "running", idempotency_key="multisurface:running")
        _step(receipts, "terminal-fixture", "terminal", str(root / "page.html"),
              "independent Python SHA-256 comparison", lambda seen: _terminal(root, call, seen), effects)
        _step(receipts, "browser-submit", "browser_exec", url,
              "independent loopback server counter before and after restart",
              lambda seen: _browser(url, call, seen, restart_browser), effects)
        _step(receipts, "desktop-click", "computer_use", str(root / "clicked"),
              "independent AppKit marker and fresh AX capture",
              lambda seen: _desktop(call, seen, fixture_factory(root, driver.resolve())), effects)
    except GATE_ERRORS as exc:
        result["reason"] = str(exc)
    finally:
        try:
            if tool_call is _live_call and "browser-submit" in effects:
                _restart_browser()
        except GATE_ERRORS as exc:
            result["cleanup_error"] = str(exc)
            result.setdefault("reason", str(exc))
        finally:
            server.shutdown()
            server.server_close()
            _restore_env("NARA_HOME", previous_home)
    result["independent_submissions"] = state["submissions"]
    if state["submissions"] != 1:
        result.setdefault("reason", "expected exactly one independent submission at the end of the mission")

    evidence_path = root / "observed.json"
    evidence_path.write_text(json.dumps({
        "tool_calls": calls, "effects": effects, "independent_submissions": state["submissions"],
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    artifacts = ArtifactStore(missions, root / "artifacts")
    artifact = artifacts.put_file(MISSION_ID, evidence_path, producer_id="independent-verifier",
                                  media_type="application/json")
    passed = "reason" not in result
    VerificationService(missions, artifacts).record(Verification(
        verification_id="verify-owned-multisurface", mission_id=MISSION_ID, criterion=CRITERION,
        verifier_id="independent-verifier", executor_id=EXECUTOR,
        status=VerificationStatus.PASS if passed else VerificationStatus.FAIL,
        evidence_artifact_ids=[artifact.artifact_id],
        method="file hash, loopback counter, AppKit marker and fresh AX state",
        explanation=result.get("reason", "all three surface effects were independently observed in order")))
    if passed:
        missions.transition(MISSION_ID, "verifying", idempotency_key="multisurface:verifying")
        mission = missions.transition(MISSION_ID, "completed", idempotency_key="multisurface:completed")
        result["status"] = "passed"
    else:
        disposition = "needs_input" if state["submissions"] or effects.get("desktop-click", {}).get("marker_present") else "failed"
        mission = missions.transition(MISSION_ID, disposition, reason=result["reason"],
                                      idempotency_key="multisurface:blocked")
    result.update(mission_status=mission.status.value, artifact_id=artifact.artifact_id,
                  event_count=len(missions.events(MISSION_ID)))
    (root / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--driver", type=Path, default=DEFAULT_DRIVER)
    args = parser.parse_args()
    result = run_gate(args.root, args.driver)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
