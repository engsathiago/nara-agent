"""Provider usage survives a truncated response followed by a failed continuation."""

from unittest.mock import MagicMock, patch

import httpx
from openai import BadRequestError

from nara_state import SessionDB
from run_agent import AIAgent
from tests.agent.test_run_agent import _mock_response


def test_metered_truncation_is_persisted_when_continuation_fails(tmp_path):
    db_path = tmp_path / "state.db"
    with (
        SessionDB(db_path=db_path) as db,
        patch("model_tools.get_tool_definitions", return_value=[]),
        patch("model_tools.check_toolset_requirements", return_value={}),
        patch("agent.process_bootstrap.OpenAI"),
        patch("agent.title_generator.maybe_auto_title", return_value=None),
    ):
        agent = AIAgent(
            api_key="test-key-1234567890", base_url="https://openrouter.ai/api/v1",
            provider="openrouter", model="test/model", quiet_mode=True, skip_context_files=True, skip_memory=True,
            session_db=db,
        )
        agent.client = MagicMock()
        create = agent.client.chat.completions.create
        rejection = BadRequestError(
            "Continuation rejected by request budget",
            response=httpx.Response(400, request=httpx.Request("POST", "https://openrouter.ai/api/v1")),
            body=None,
        )
        create.side_effect = [
            _mock_response(
                content="A partial reply",
                finish_reason="length",
                usage={"prompt_tokens": 120, "completion_tokens": 32, "total_tokens": 152},
            ),
            rejection,
        ]

        result = agent.run_conversation("Give me a detailed answer")

        assert not result["completed"]
        assert create.call_count == 2
        with SessionDB(db_path=db_path) as reader:
            row = reader.get_session(agent.session_id)
            assert (row["input_tokens"], row["output_tokens"], row["api_call_count"]) == (120, 32, 1)
            route = reader.get_recent_session_model_route(agent.session_id)
            assert route["billing_provider"] == "openrouter"
            assert route["api_call_count"] == 1

        create.side_effect = [
            _mock_response(content="No usage returned."),
            _mock_response(
                content="A complete reply",
                usage={"prompt_tokens": 180, "completion_tokens": 11, "total_tokens": 191},
            ),
        ]
        resumed = agent.run_conversation("Follow up", conversation_history=result["messages"])
        assert resumed["completed"]
        assert agent.session_cost_status == "unknown"

        finished = agent.run_conversation("Continue", conversation_history=resumed["messages"])
        assert finished["completed"]
        assert agent.session_api_calls == 3
        session_id = agent.session_id

    with SessionDB(db_path=db_path) as reopened:
        row = reopened.get_session(session_id)
        assert (row["input_tokens"], row["output_tokens"], row["api_call_count"]) == (300, 43, 2)
