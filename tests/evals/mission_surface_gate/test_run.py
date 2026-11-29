"""One mission survives CLI and fresh authenticated dashboard hosts."""

from __future__ import annotations

import json

import pytest

from evals.mission_surface_gate.run import run


@pytest.mark.platforms("posix")
def test_cli_dashboard_event_log_is_one_and_unauthenticated_read_is_denied(tmp_path):
    output = tmp_path / "surface"
    receipt = run(output)

    assert receipt["status"] == "passed"
    assert receipt["unauthenticated_status"] == 401
    assert receipt["dashboard_processes"] == 2
    assert receipt["event_count_before"] == 1
    assert receipt["event_count_after"] == 2
    assert receipt["cli_dashboard_event_log_equal"] is True
    assert receipt["duplicate_missions"] == 0
    assert receipt["desktop_client_exercised"] is False
    assert receipt["gateway_mission_resume_exercised"] is False
    assert json.loads((output / "result.json").read_text()) == receipt
