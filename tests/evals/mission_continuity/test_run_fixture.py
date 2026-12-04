from __future__ import annotations

import os
import signal

import pytest

from evals.mission_continuity.run_fixture import run_fixture


@pytest.mark.skipif(os.name != "posix", reason="requires SIGKILL")
def test_vertical_fixture_survives_crash_and_completes_once(tmp_path):
    result = run_fixture(tmp_path / "fixture")

    assert result["status"] == "passed"
    assert result["mission_status"] == "completed"
    assert result["fault_exit_code"] == -signal.SIGKILL
    assert len({os.getpid(), result["crashed_pid"], result["recovery_pid"]}) == 3
    assert result["effect_count"] == 1
    assert result["receipt_status"] == "confirmed"
    assert result["artifact_verified"] is True
    assert result["browser_observation"]["completion_marker"] is True
    assert result["completion_blockers"] == []
