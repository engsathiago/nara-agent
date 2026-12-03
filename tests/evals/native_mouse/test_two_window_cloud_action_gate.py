"""A cloud plan must bind to the selected owned window without persisting its key."""

import json

from evals.native_mouse.two_window_cloud_action_gate import MODEL, model_plan
from evals.native_mouse.two_window_gate import (
    DECOY_TITLE, TARGET_TITLE, validate_plan,
)


def test_cloud_planner_selects_owned_window_and_actions(tmp_path, monkeypatch):
    import run_agent

    profile = tmp_path / "profile"
    profile.mkdir()
    credential = tmp_path / "credential.env"
    credential.write_text("OLLAMA_API_KEY=synthetic-private-key\n")
    monkeypatch.setenv("NARA_HOME", str(profile))
    monkeypatch.setenv("NARA_CLOUD_PROBE_ENV_FILE", str(credential))
    observation = {"objective_window": TARGET_TITLE, "exact_text": "nara-mouse-fixture-OK",
                   "windows": [
                       {"title": DECOY_TITLE, "window_id": 71, "field_coordinate": [31, 92],
                        "button_label": "Archive", "button_element": 4},
                       {"title": TARGET_TITLE, "window_id": 72, "field_coordinate": [400, 294],
                        "button_label": "Record", "button_element": 2}]}

    class Agent:
        provider = "ollama-cloud"
        model = MODEL
        session_api_calls = 1
        session_cost_status = "unknown"

        def __init__(self, **kwargs):
            assert kwargs["api_key"] == "synthetic-private-key"
            assert kwargs["skip_context_files"] and kwargs["save_trajectories"] is False

        def run_conversation(self, prompt):
            assert TARGET_TITLE in prompt and DECOY_TITLE in prompt
            return {"completed": True, "final_response": json.dumps({
                "window_id": 72, "actions": [
                    {"action": "click", "coordinate": [400, 294]},
                    {"action": "type", "text": observation["exact_text"]},
                    {"action": "click", "element": 2}]})}

        def close(self):
            pass

    monkeypatch.setattr(run_agent, "AIAgent", Agent)
    proposal = model_plan(tmp_path, observation)
    assert validate_plan(proposal, observation) == proposal["actions"]
    assert proposal["receipt"]["api_calls"] == 1
    assert "synthetic-private-key" not in json.dumps(proposal)
    assert "synthetic-private-key" not in (tmp_path / "model-response.txt").read_text()
