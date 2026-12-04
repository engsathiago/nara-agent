"""Opt-in live Nara coordinate-click gate against one owned macOS AppKit window."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time
from typing import Any

from model_tools import handle_function_call
from tools.computer_use.tool import release_computer_use_session, set_approval_callback

TITLE = "Nara Coordinate Fixture"
BUTTON = "Confirmar Nara"
SESSION = "nara-owned-coordinate-gate"


def _call(args: dict[str, Any]) -> dict[str, Any]:
    raw = handle_function_call("computer_use", args, task_id=SESSION, session_id=SESSION)
    response = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(response, dict):
        raise RuntimeError("computer_use returned a non-object response")
    return response


def coordinate_from_capture(summary: str) -> tuple[int, int]:
    """Map AX desktop bounds into the driver's window-local screenshot pixels."""
    image = re.search(r"capture mode=ax (\d+)x(\d+) window='Nara Coordinate Fixture'", summary)
    window = re.search(r"#0 AXWindow 'Nara Coordinate Fixture' @ \((\d+), (\d+), (\d+), (\d+)\)", summary)
    button = re.search(r"#\d+ AXButton 'Confirmar Nara' @ \((\d+), (\d+), (\d+), (\d+)\)", summary)
    if summary.startswith("capture mode=ax 0x0"):
        raise RuntimeError("owned window capture returned 0x0; no coordinate click dispatched")
    if not image or not window or not button:
        raise RuntimeError("owned window capture or exact AX button unavailable; no coordinate click dispatched")
    image_width, image_height = map(int, image.groups())
    wx, wy, ww, wh = map(int, window.groups())
    bx, by, bw, bh = map(int, button.groups())
    if min(image_width, image_height, ww, wh, bw, bh) <= 0:
        raise RuntimeError("invalid capture/window/button dimensions; no coordinate click dispatched")
    center_x, center_y = bx + bw / 2, by + bh / 2
    if not (wx < center_x < wx + ww and wy < center_y < wy + wh):
        raise RuntimeError("AX button center lies outside exact owned window")
    x = round((center_x - wx) * image_width / ww)
    y = round((center_y - wy) * image_height / wh)
    if not (0 < x < image_width and 0 < y < image_height):
        raise RuntimeError("mapped button center lies outside window screenshot")
    return x, y


def _effect(path: Path, timeout: float = 2) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return path.read_text(encoding="utf-8") == "clicked\n"
        time.sleep(0.1)
    return False


def _owned_window(pid: int) -> dict[str, Any]:
    windows = _call({"action": "list_windows"}).get("windows", [])
    own = [w for w in windows if w.get("pid") == pid and w.get("title") == TITLE
           and w.get("app_name") == TITLE and not w.get("off_screen")]
    if len(own) != 1:
        raise RuntimeError(f"exact owned visible window not found (matches={len(own)})")
    return own[0]


def _capture_owned(pid: int, window_id: int) -> tuple[int, dict[str, Any]]:
    """Refresh a stale window id once, never crossing the owned PID/title fence."""
    for attempt in range(2):
        capture = _call({"action": "capture", "mode": "ax", "pid": pid,
                         "window_id": window_id})
        if capture.get("ok") is not False and capture.get("summary"):
            return window_id, capture
        if attempt == 0:
            window_id = _owned_window(pid)["window_id"]
    raise RuntimeError(f"owned AX capture unavailable after relisting: "
                       f"{capture.get('code') or capture.get('message') or 'empty result'}")


def _fixture_app(root: Path) -> Path:
    app = root / "NaraCoordinateFixture.app"
    binary = app / "Contents" / "MacOS" / "NaraCoordinateFixture"
    binary.parent.mkdir(parents=True)
    env = os.environ.copy()
    env["CLANG_MODULE_CACHE_PATH"] = str(root / "clang-cache")
    subprocess.run(["swiftc", str(Path(__file__).with_name("fixture.swift")), "-o", str(binary)],
                   check=True, capture_output=True, text=True, timeout=120, env=env)
    (app / "Contents" / "Info.plist").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<plist version="1.0"><dict>'
        '<key>CFBundleName</key><string>Nara Coordinate Fixture</string>'
        '<key>CFBundleIdentifier</key><string>dev.nara.coordinate-fixture</string>'
        '<key>CFBundleExecutable</key><string>NaraCoordinateFixture</string>'
        '<key>CFBundlePackageType</key><string>APPL</string>'
        '<key>NSHighResolutionCapable</key><true/>'
        '</dict></plist>\n', encoding="utf-8")
    return app


def run_gate(root: Path, driver: Path) -> dict[str, Any]:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    profile = root / "profile"
    profile.mkdir()
    result: dict[str, Any] = {"gate": "owned macOS coordinate click", "status": "blocked",
                               "tool": "computer_use", "profile_scope": "isolated_local_test"}
    previous_home = os.environ.get("NARA_HOME")
    previous_driver = os.environ.get("NARA_CUA_DRIVER_CMD")
    pid: int | None = None
    try:
        if not driver.is_file():
            raise RuntimeError(f"CuaDriver executable absent: {driver}")
        app = _fixture_app(root)
        ready, clicked = root / "ready", root / "clicked"
        subprocess.run(["open", "-n", str(app), "--args", str(clicked), str(ready)],
                       check=True, capture_output=True, text=True, timeout=20)
        deadline = time.monotonic() + 20
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        if not ready.exists():
            raise RuntimeError("owned AppKit fixture did not report its PID")
        pid = int(ready.read_text(encoding="utf-8").strip())
        os.environ["NARA_HOME"] = str(profile)
        os.environ["NARA_CUA_DRIVER_CMD"] = str(driver)
        window_id = _owned_window(pid)["window_id"]
        result.update(fixture_pid=pid, window_id=window_id)
        window_id, capture = _capture_owned(pid, window_id)
        result["window_id"] = window_id
        result["capture_summary"] = " | ".join(capture.get("summary", "").splitlines()[:2])
        coordinate = coordinate_from_capture(capture.get("summary", ""))
        if clicked.exists():
            raise RuntimeError("fixture was already clicked before Nara input")
        set_approval_callback(lambda *_args, **_kwargs: "once")
        attempts: list[dict[str, Any]] = []
        for mode, bring_to_front in (("background", False), ("foreground", True)):
            if mode == "foreground":
                window_id, fresh = _capture_owned(pid, window_id)
                coordinate = coordinate_from_capture(fresh.get("summary", ""))
            action = _call({"action": "click", "coordinate": list(coordinate),
                            "delivery_mode": mode, "bring_to_front": bring_to_front})
            attempts.append({"mode": mode, "coordinate": list(coordinate),
                             "ok": action.get("ok"), "code": action.get("code"),
                             "effect": action.get("effect"), "message": action.get("message")})
            if action.get("ok") is not True:
                raise RuntimeError(f"{mode} coordinate click refused: {action.get('message')}")
            if _effect(clicked):
                result.update(status="passed", fixture_pid=pid, window_id=window_id,
                              coordinate=list(coordinate), delivery_mode=mode,
                              independent_state="clicked")
                break
        result["attempts"] = attempts
        if result["status"] != "passed":
            raise RuntimeError("driver reported coordinate clicks, but owned app never wrote clicked state")
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        result["reason"] = str(exc)
    finally:
        set_approval_callback(None)
        release_computer_use_session(SESSION)
        if pid is not None:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        if previous_home is None:
            os.environ.pop("NARA_HOME", None)
        else:
            os.environ["NARA_HOME"] = previous_home
        if previous_driver is None:
            os.environ.pop("NARA_CUA_DRIVER_CMD", None)
        else:
            os.environ["NARA_CUA_DRIVER_CMD"] = previous_driver
        (root / "result.json").write_text(json.dumps(result, indent=2,
                                      ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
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
