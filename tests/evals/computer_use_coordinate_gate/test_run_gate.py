"""The coordinate gate uses the live screenshot frame and requires app effect."""

from pathlib import Path

import pytest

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
