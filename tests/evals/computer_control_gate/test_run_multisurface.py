"""The multisurface mission preserves independently verified effects on partial failure."""

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import urllib.request

import pytest

from evals.computer_control_gate.run_multisurface import MISSION_ID, run_gate
from evals.computer_use_ax_gate.run_gate import BUTTON, TITLE
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore


def _run(root: Path, *, desktop_failure=None, submit=True):
    calls: list[tuple[str, str | None]] = []
    clicked = root / "clicked"
    pid = 801
    window_id = 208

    def call(tool, args, session):
        assert session == MISSION_ID
        action = args.get("action")
        calls.append((tool, action))
        if tool == "terminal":
            digest = hashlib.sha256((root / "page.html").read_bytes()).hexdigest()
            return {"exit_code": 0, "output": digest}
        if tool == "browser_exec":
            url = re.search(r"http://127\.0\.0\.1:\d+/", args["code"]).group()
            if "/state" in args["code"]:
                with urllib.request.urlopen(url + "state", timeout=5) as response:
                    return {"success": True, "output": response.read().decode()}
            if submit:
                request = urllib.request.Request(url + "record", data=b"", method="POST")
                with urllib.request.urlopen(request, timeout=5) as response:
                    assert b"nara-owned-commit:1" in response.read()
            return {"success": True, "output": "nara-owned-commit:1"}
        assert tool == "computer_use"
        if action == "list_windows":
            windows = [{"pid": pid + 1, "title": TITLE, "window_id": window_id + 1}]
            if desktop_failure != "missing_window":
                windows.append({"pid": pid, "title": TITLE, "window_id": window_id})
            return {"windows": windows}
        if action == "capture":
            assert args == {"pid": pid, "window_id": window_id, "action": "capture", "mode": "ax"}
            if desktop_failure == "failed_capture" or (clicked.exists() and desktop_failure == "failed_recapture"):
                return {"error": "capture_unavailable"}
            label = "PENDING" if desktop_failure == "stale_after_label" else (
                "CLICKED" if clicked.exists() else "PENDING")
            elements = [{"index": 4, "role": "AXStaticText", "label": label}]
            if desktop_failure != "missing_button":
                elements.append({"index": 3, "role": "AXButton", "label": BUTTON})
            elements.append({"index": 99, "role": "AXMenuItem", "label": "PRIVATE-FILE"})
            return {"mode": "ax", "window_title": TITLE, "elements": elements}
        assert args == {"action": "click", "element": 3}
        if desktop_failure != "missing_effect":
            clicked.write_text("clicked\n", encoding="utf-8")
        return {"ok": True, "effect": "confirmed"}

    @contextmanager
    def fixture(_, _driver):
        def press(press_call, element):
            return press_call("computer_use", {"action": "click", "element": element})

        yield pid, clicked, press

    result = run_gate(root, tool_call=call, fixture_factory=fixture, restart_browser=lambda: None)
    return result, calls


def _receipt_status(root: Path, receipt_id: str) -> str:
    receipt = ReceiptStore(MissionStore(root / "missions.db")).get(MISSION_ID, receipt_id)
    return receipt.effect_status.value


def test_passes_when_all_three_surfaces_are_verified_in_one_mission(tmp_path: Path) -> None:
    root = tmp_path / "gate"
    result, calls = _run(root)

    assert result["status"] == "passed"
    assert calls == [
        ("terminal", None), ("browser_exec", None), ("browser_exec", None),
        ("computer_use", "list_windows"), ("computer_use", "capture"),
        ("computer_use", "click"), ("computer_use", "capture"),
    ]
    mission = MissionStore(root / "missions.db").reconstruct(MISSION_ID)
    assert mission.status.value == "completed"
    assert set(mission.receipts) == {"terminal-fixture", "browser-submit", "desktop-click"}
    assert all(receipt["effect_status"] == "confirmed" for receipt in mission.receipts.values())
    assert all(receipt["mission_id"] == MISSION_ID for receipt in mission.receipts.values())
    assert result["effects"]["desktop-click"]["independent_state"] == "clicked"
    evidence = json.loads((root / "observed.json").read_text(encoding="utf-8"))
    assert len(evidence["tool_calls"][3]["result"]["windows"]) == 1
    assert "PRIVATE-FILE" not in json.dumps(evidence)


def test_app_marker_proves_effect_when_ax_omits_updated_text(tmp_path: Path) -> None:
    result, _ = _run(tmp_path / "gate", desktop_failure="stale_after_label")
    assert result["status"] == "passed"
    assert result["effects"]["desktop-click"]["independent_state"] == "clicked"
    assert result["effects"]["desktop-click"]["ax_recapture_shows_state"] is False


@pytest.mark.parametrize("failure", ["missing_window", "failed_capture", "missing_button"])
def test_unobservable_window_or_button_blocks_without_click(tmp_path: Path, failure: str) -> None:
    root = tmp_path / "gate"
    result, calls = _run(root, desktop_failure=failure)

    assert result["status"] == "blocked"
    assert result["mission_status"] == "needs_input"
    assert ("computer_use", "click") not in calls
    assert _receipt_status(root, "terminal-fixture") == "confirmed"
    assert _receipt_status(root, "browser-submit") == "confirmed"
    assert _receipt_status(root, "desktop-click") == "failed"


@pytest.mark.parametrize(("failure", "receipt_status"), [
    ("missing_effect", "failed"), ("failed_recapture", "unknown"),
])
def test_click_claim_requires_independent_effect_and_fresh_capture(
    tmp_path: Path, failure: str, receipt_status: str,
) -> None:
    root = tmp_path / "gate"
    result, calls = _run(root, desktop_failure=failure)

    assert result["status"] == "blocked"
    assert calls.count(("computer_use", "click")) == 1
    assert _receipt_status(root, "desktop-click") == receipt_status
    assert (root / "observed.json").is_file()


def test_browser_claim_without_post_blocks_before_desktop(tmp_path: Path) -> None:
    root = tmp_path / "gate"
    result, calls = _run(root, submit=False)

    assert result["status"] == "blocked"
    assert result["mission_status"] == "failed"
    assert calls == [("terminal", None), ("browser_exec", None)]
    assert _receipt_status(root, "browser-submit") == "failed"
