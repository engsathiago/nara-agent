"""The real sequential model loop preserves each delegation envelope identity."""

import json

from tests.e2e.core.history._helpers import OFFLINE_CONFIG, NO_BACKGROUND_REVIEW
from tests.fakes.fake_llm_provider import FakeLLMServer, Text, ToolCall


def test_model_loop_passes_delegate_envelope_ids(tmp_path, monkeypatch):
    from nara_state import SessionDB
    from run_agent import AIAgent

    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    monkeypatch.setenv("NARA_SINGLE_QUERY_SESSION", "1")
    (tmp_path / "config.yaml").write_text(OFFLINE_CONFIG + NO_BACKGROUND_REVIEW, encoding="utf-8")
    seen = []
    def delegate(**kwargs):
        seen.append((kwargs["goal"], kwargs.get("tool_call_id")))
        return json.dumps({"results": [{"status": "completed", "summary": "fixture child result"}]})
    monkeypatch.setattr("tools.delegate_tool.delegate_task", delegate)
    goals = ["Inspect the first fixture.", "Inspect the second fixture."]
    script = [ToolCall("delegate_task", {"goal": goals[0]}, parallel=[("delegate_task", {"goal": goals[1]})]),
              Text("Both fixture tasks returned.")]
    with FakeLLMServer(script) as server:
        db = SessionDB(db_path=tmp_path / "state.db")
        parent = AIAgent(provider="custom", model="fixture-parent", base_url=server.base_url, api_key="fixture",
                         session_db=db, session_id="identity-parent", enabled_toolsets=["delegation"],
                         quiet_mode=True, platform="cli", max_iterations=3, skip_background_review=True)
        try:
            result = parent.run_conversation("Delegate the two independent fixture inspections.")
            assert result["completed"]
            requests = server.main_requests()
            assert len(requests) == 2
            messages = requests[-1]["messages"]
            calls = [call for message in messages for call in message.get("tool_calls", [])
                     if call["function"]["name"] == "delegate_task"]
            expected = [(json.loads(call["function"]["arguments"])["goal"], call["id"]) for call in calls]
            assert len(expected) == 2 and len({call_id for _, call_id in expected}) == 2
            assert seen == expected
            assert {message["tool_call_id"] for message in messages if message["role"] == "tool"} == {
                call_id for _, call_id in expected}
        finally:
            parent.close()
            db.close()
