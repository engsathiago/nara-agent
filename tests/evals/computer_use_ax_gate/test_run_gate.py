"""The tool's transport claim alone must not pass the global mouse gate."""

from pathlib import Path

import pytest

from evals.computer_use_ax_gate.run_gate import verify_observed_state


def test_axpress_claim_without_owned_app_effect_fails(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="wrote no state"):
        verify_observed_state({"ok": True, "message": "Performed AXPress"}, tmp_path / "clicked")


def test_owned_app_effect_requires_successful_axpress_and_exact_state(tmp_path: Path) -> None:
    state = tmp_path / "clicked"
    state.write_text("clicked\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="AXPress failed"):
        verify_observed_state({"ok": False}, state)
    assert verify_observed_state({"ok": True}, state) == "clicked"
    state.write_text("clicked twice\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="unexpected state"):
        verify_observed_state({"ok": True}, state)
