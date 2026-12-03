"""A gateway chat turn starts one durable mission and projects it everywhere."""

from __future__ import annotations

import json

import pytest

from evals.mission_gateway_start_gate.run import run


@pytest.mark.platforms("posix")
def test_gateway_chat_starts_one_mission_visible_in_cli_and_dashboard(tmp_path):
    output = tmp_path / "gateway-start"
    receipt = run(output)

    assert receipt["status"] == "passed", receipt
    assert receipt["mission_event_count"] == 4
    assert receipt["cli_dashboard_event_log_equal"] is True
    assert receipt["model_selection_proven"] is False
    assert receipt["model_requests"] >= 2
    assert json.loads((output / "result.json").read_text(encoding="utf-8")) == receipt
