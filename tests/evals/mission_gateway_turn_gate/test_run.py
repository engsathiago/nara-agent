"""The API chat loop, mission store, CLI and dashboard keep one durable identity."""

from __future__ import annotations

import json

import pytest

from evals.mission_gateway_turn_gate.run import run


@pytest.mark.platforms("posix")
def test_api_chat_resumes_one_cli_mission_and_repeats_without_events(tmp_path):
    output = tmp_path / "gateway-turn"
    receipt = run(output)

    assert receipt["status"] == "passed", receipt
    assert receipt["gateway_chat_turns"] == 2
    assert receipt["mission_event_count"] == 4
    assert receipt["duplicate_goal_bound_events"] == 0
    assert receipt["goal_persisted"] is True
    assert receipt["cli_dashboard_event_log_equal"] is True
    assert receipt["messaging_adapter_exercised"] is False
    assert receipt["electron_client_exercised"] is False
    assert receipt["unassisted_model_selection_proven"] is False
    assert json.loads((output / "result.json").read_text(encoding="utf-8")) == receipt
