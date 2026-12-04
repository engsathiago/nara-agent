"""The coordinate gate uses the live screenshot frame and requires app effect."""

from pathlib import Path

import pytest

from evals.computer_use_coordinate_gate import run_gate
from evals.computer_use_coordinate_gate.run_gate import _effect, coordinate_from_capture


CAPTURE = (
    "capture mode=ax 960x544 window='Nara Coordinate Fixture'\n"
    "  #0 AXWindow 'Nara Coordinate Fixture' @ (90, 620, 480, 272)\n"
    "  #1 AXButton 'Confirmar Nara' @ (219, 786, 222, 52)\n"
)


def test_ax_desktop_bounds_map_to_window_local_retina_pixels() -> None:
    assert coordinate_from_capture(CAPTURE) == (480, 384)
    with pytest.raises(RuntimeError, match="capture returned 0x0"):
        coordinate_from_capture("capture mode=ax 0x0\n0 interactable element(s):")


def test_driver_claim_needs_exact_owned_app_state(tmp_path: Path) -> None:
    state = tmp_path / "clicked"
    assert _effect(state, timeout=0) is False
    state.write_text("wrong\n", encoding="utf-8")
    assert _effect(state, timeout=0.1) is False
    state.write_text("clicked\n", encoding="utf-8")
    assert _effect(state, timeout=0.1) is True


def test_stale_window_recovery_requires_same_owned_pid_and_title(monkeypatch) -> None:
    calls = []

    def call(args):
        calls.append(args)
        if args["action"] == "list_windows":
            return {"windows": [
                {"pid": 17, "title": run_gate.TITLE, "app_name": run_gate.TITLE,
                 "off_screen": False, "window_id": 42},
                {"pid": 18, "title": run_gate.TITLE, "app_name": run_gate.TITLE,
                 "off_screen": False, "window_id": 99},
            ]}
        return {"ok": args["window_id"] == 42,
                "summary": CAPTURE if args["window_id"] == 42 else ""}

    monkeypatch.setattr(run_gate, "_call", call)
    window_id, capture = run_gate._capture_owned(17, 41)
    assert window_id == 42
    assert capture["summary"] == CAPTURE
    assert [entry["action"] for entry in calls] == ["capture", "list_windows", "capture"]
    assert calls[-1]["pid"] == 17

    def wrong_owner(_args):
        return {"windows": [{"pid": 18, "title": run_gate.TITLE,
                              "app_name": run_gate.TITLE, "off_screen": False,
                              "window_id": 99}]}

    monkeypatch.setattr(run_gate, "_call", wrong_owner)
    with pytest.raises(RuntimeError, match="exact owned visible window not found"):
        run_gate._capture_owned(17, 41)


def test_capture_accepts_real_tool_response_without_ok_field(monkeypatch) -> None:
    monkeypatch.setattr(run_gate, "_call", lambda _args: {"summary": CAPTURE})
    window_id, capture = run_gate._capture_owned(17, 41)
    assert window_id == 41
    assert coordinate_from_capture(capture["summary"]) == (480, 384)
