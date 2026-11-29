"""Opt-in live Nara computer_use AX gate against an owned macOS window."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time
from typing import Any

from model_tools import handle_function_call
from tools.computer_use.tool import release_computer_use_session, set_approval_callback


TITLE = "Nara CUA AppKit Fixture 20261129"
BUTTON = "Confirmar Nara"
SESSION = "owned-computer-use-ax-gate"


def _call(args: dict[str, Any]) -> dict[str, Any]:
    raw = handle_function_call("computer_use", args, task_id=SESSION, session_id=SESSION)
    result = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(result, dict):
        raise RuntimeError(f"computer_use returned {type(result).__name__}, expected object")
    return result


def _wait_for(path: Path, process: subprocess.Popen[str], timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return
        if process.poll() is not None:
            raise RuntimeError(f"owned AppKit fixture exited early with code {process.returncode}")
        time.sleep(0.1)
    raise TimeoutError(f"owned AppKit fixture did not create {path.name}")


def verify_observed_state(action: dict[str, Any], path: Path) -> str:
    """Accept AXPress only when the owned app independently wrote its marker."""
    if action.get("ok") is not True:
        raise RuntimeError(f"Nara AXPress failed: {action.get('error') or action.get('message')}")
    if not path.exists():
        raise RuntimeError("Nara reported AXPress, but owned fixture wrote no state")
    observed = path.read_text(encoding="utf-8")
    if observed != "clicked\n":
        raise RuntimeError(f"owned fixture wrote unexpected state: {observed!r}")
    return observed.strip()


def run_gate(root: Path, driver: Path) -> dict[str, Any]:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    profile = root / "profile"
    profile.mkdir()
    fixture = Path(__file__).with_name("fixture.swift")
    binary = root / "nara-cua-owned-fixture"
    ready = root / "ready"
    clicked = root / "clicked"
    result: dict[str, Any] = {"gate": "owned macOS AX control", "status": "blocked",
                               "tool": "computer_use", "profile_scope": "isolated_local_test"}
    previous_home = os.environ.get("NARA_HOME")
    previous_driver = os.environ.get("NARA_CUA_DRIVER_CMD")
    process: subprocess.Popen[str] | None = None
    try:
        if not driver.is_file():
            raise RuntimeError(f"CuaDriver executable absent: {driver}")
        compile_env = os.environ.copy()
        compile_env["CLANG_MODULE_CACHE_PATH"] = str(root / "clang-cache")
        subprocess.run(["swiftc", str(fixture), "-o", str(binary)], check=True,
                       env=compile_env, capture_output=True, text=True, timeout=120)
        process = subprocess.Popen([str(binary), str(clicked), str(ready)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   text=True, start_new_session=True)
        _wait_for(ready, process, 20)
        os.environ["NARA_HOME"] = str(profile)
        os.environ["NARA_CUA_DRIVER_CMD"] = str(driver)
        windows = _call({"action": "list_windows"}).get("windows", [])
        own = [w for w in windows if w.get("title") == TITLE and w.get("pid") == process.pid]
        if len(own) != 1:
            raise RuntimeError(f"owned fixture window not uniquely discoverable (matches={len(own)})")
        window = own[0]
        capture = _call({"action": "capture", "mode": "ax", "pid": process.pid,
                         "window_id": window["window_id"]})
        summary = capture.get("summary", "")
        match = re.search(r"^\s*#(\d+) AXButton 'Confirmar Nara'", summary, re.MULTILINE)
        if match is None:
            raise RuntimeError("owned Confirmar Nara button absent from Nara AX capture")
        if clicked.exists():
            raise RuntimeError("owned fixture already shows effect before click")
        # Approval is restricted by the exact PID/title/window and button checks above.
        set_approval_callback(lambda *_args, **_kwargs: "once")
        action = _call({"action": "click", "element": int(match.group(1))})
        result["tool_claim"] = {k: action.get(k) for k in ("ok", "effect", "verified", "message")}
        if action.get("ok") is not True:
            verify_observed_state(action, clicked)
        try:
            _wait_for(clicked, process, 5)
        except TimeoutError:
            # Preserve the distinction between a tool-level claim and observed effect.
            verify_observed_state(action, clicked)
        observed = verify_observed_state(action, clicked)
        after = _call({"action": "capture", "mode": "ax", "pid": process.pid,
                       "window_id": window["window_id"]})
        result.update(status="passed", fixture_pid=process.pid,
                      window_id=window["window_id"], element=int(match.group(1)),
                      independent_state=observed.strip(),
                      ax_recapture_shows_state=("CLICKED" in after.get("summary", "")))
    except (OSError, RuntimeError, TimeoutError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        result["reason"] = str(exc)
    finally:
        set_approval_callback(None)
        release_computer_use_session(SESSION)
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        if previous_home is None:
            os.environ.pop("NARA_HOME", None)
        else:
            os.environ["NARA_HOME"] = previous_home
        if previous_driver is None:
            os.environ.pop("NARA_CUA_DRIVER_CMD", None)
        else:
            os.environ["NARA_CUA_DRIVER_CMD"] = previous_driver
        (root / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False,
                                                      sort_keys=True) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--driver", type=Path,
                        default=Path("/Applications/CuaDriver.app/Contents/MacOS/cua-driver"))
    args = parser.parse_args()
    result = run_gate(args.root, args.driver)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
