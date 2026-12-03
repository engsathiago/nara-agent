"""A killed file-tool worker leaves an observable effect and a pending receipt."""

import pytest

from evals.mission_continuity.run_effect_crash import run


@pytest.mark.platforms("posix")
def test_effect_is_reconciled_without_repeating_the_write(tmp_path):
    result = run(tmp_path / "effect-crash")

    assert result["status"] == "passed"
    assert result["crash_point"] == "after_file_effect_before_receipt_settlement"
    assert result["crash_signal"] == "SIGKILL"
    assert result["crashed_pid"] != result["recovery_pid"]
    assert result["effect_attempt_count"] == 1
    assert result["prepared_receipt_events"] == result["settled_receipt_events"] == 1
    assert result["receipt_status"] == "confirmed"
    assert result["recovery_status"] == "needs_input"
    assert result["diagnostic_count"] == 1
    assert result["mission_status"] == "completed"
    assert result["verification_status"] == "pass"
