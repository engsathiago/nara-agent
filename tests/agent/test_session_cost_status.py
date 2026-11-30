"""A partially priced session must not turn into a fully priced total."""

from decimal import Decimal
from types import SimpleNamespace

from agent.usage_pricing import CostResult


def test_cost_unknown_is_sticky_across_priced_calls(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from run_agent import AIAgent
    from agent import turn_usage

    agent = AIAgent(
        api_key="test", base_url="http://127.0.0.1:1/v1", provider="openai",
        api_mode="chat_completions", model="fixture-model", session_id="cost-test",
        platform="cli", quiet_mode=True, skip_context_files=True, skip_memory=True,
        save_trajectories=False, enabled_toolsets=["file"],
    )
    costs = iter((
        CostResult(Decimal("0.01"), "estimated", "official_docs_snapshot", "$0.01"),
        CostResult(None, "unknown", "none", "n/a"),
        CostResult(Decimal("0.02"), "estimated", "official_docs_snapshot", "$0.02"),
    ))
    monkeypatch.setattr(turn_usage, "estimate_usage_cost", lambda *args, **kwargs: next(costs))
    response = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20,
                                                      total_tokens=120))
    try:
        statuses = []
        for call in range(1, 4):
            turn_usage.record_response_usage(
                agent, response, messages=[{"role": "user", "content": "fixture"}],
                api_call_count=call, api_duration=0.01, compression_attempts=0,
                max_compression_attempts=3,
            )
            statuses.append(agent.session_cost_status)
        assert statuses == ["estimated", "unknown", "unknown"]
        assert agent.session_estimated_cost_usd == 0.03
        assert agent.session_cost_source == "none"
        agent.reset_session_state()
        assert agent._session_cost_unknown_seen is False
        assert agent.session_cost_status == "unknown"
    finally:
        agent.close()


def test_missing_usage_makes_later_priced_total_unknown(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from run_agent import AIAgent
    from agent import turn_usage

    agent = AIAgent(
        api_key="test", base_url="http://127.0.0.1:1/v1", provider="openai",
        api_mode="chat_completions", model="fixture-model", session_id="missing-usage",
        platform="cli", quiet_mode=True, skip_context_files=True, skip_memory=True,
        save_trajectories=False, enabled_toolsets=["file"],
    )
    monkeypatch.setattr(turn_usage, "estimate_usage_cost", lambda *args, **kwargs:
                        CostResult(Decimal("0.01"), "estimated", "official_docs_snapshot", "$0.01"))
    try:
        turn_usage.record_response_usage(
            agent, SimpleNamespace(usage=None), messages=[], api_call_count=1,
            api_duration=0.01, compression_attempts=0, max_compression_attempts=3,
        )
        turn_usage.record_response_usage(
            agent, SimpleNamespace(usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20,
                                                           total_tokens=120)),
            messages=[], api_call_count=2, api_duration=0.01, compression_attempts=0,
            max_compression_attempts=3,
        )
        assert agent.session_estimated_cost_usd == 0.01
        assert agent.session_cost_status == "unknown"
    finally:
        agent.close()
