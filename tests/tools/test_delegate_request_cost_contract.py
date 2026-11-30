"""The real delegation surface executes a contracted worker and stops before overspending."""

import json
import queue
import pytest
import nara_yaml as yaml

from tests.e2e.core.history._helpers import OFFLINE_CONFIG, NO_BACKGROUND_REVIEW
from tests.fakes.fake_llm_provider import FakeLLMServer, Text, ToolCall
from tests.agent.test_request_cost_budget import contract


@pytest.mark.parametrize("limit,expected_requests", [(.02, 2), (.01, 1)])
def test_real_child_reserves_before_each_http_request(tmp_path, monkeypatch, limit, expected_requests):
    from run_agent import AIAgent
    from nara_state import SessionDB
    from tools.process_registry import process_registry
    completion_queue = queue.Queue()
    monkeypatch.setattr(process_registry, "completion_queue", completion_queue)
    fixture = tmp_path / "fact.txt"
    fixture.write_text("CONTRACTED-WORKER", encoding="utf-8")
    with FakeLLMServer([ToolCall("read_file", {"path": str(fixture)}), Text("CONTRACTED-WORKER")]) as server:
        home = tmp_path / "profile"
        home.mkdir()
        config = {"delegation": {"provider": "custom", "base_url": server.base_url, "model": "budget-model",
                                 "api_key": "fixture", "max_iterations": 3, "max_worker_cost_usd": limit,
                                 "worker_request_cost_contracts": contract(server.base_url),
                                 "fallback_providers": [{"provider": "custom", "base_url": server.base_url,
                                                         "model": "uncontracted-fallback", "api_key": "fixture"}]}}
        (home / "config.yaml").write_text(yaml.safe_dump(config) + OFFLINE_CONFIG + NO_BACKGROUND_REVIEW, encoding="utf-8")
        monkeypatch.setenv("NARA_HOME", str(home))
        monkeypatch.setenv("HOME", str(tmp_path))
        db = SessionDB(db_path=home / "state.db")
        db.ensure_session("parent", source="cli")
        parent = AIAgent(provider="custom", base_url=server.base_url, api_key="fixture", model="parent-model",
                         session_db=db, session_id="parent", quiet_mode=True, platform="cli",
                         enabled_toolsets=["delegation", "file"], skip_background_review=True)
        try:
            receipt = json.loads(parent._invoke_tool("delegate_task", {"goal": "Read the fixture and answer its content.",
                                               "toolsets": ["file"], "background": False}, "parent-task", tool_call_id="contract-call"))
            completion = completion_queue.get(timeout=30)
            assert completion["delegation_id"] == receipt["delegation_id"]
            assert len(server.main_requests()) == expected_requests, completion
            entry = completion["results"][0]
            assert entry["request_cost_budget"]["admitted_requests"] == expected_requests
            assert entry["request_cost_budget"]["reserved_ceiling_usd"] == limit
            assert entry["request_cost_budget"]["external_invoice_verified"] is False
            worker_id = entry["request_cost_budget"]["worker_session_id"]
            assert db.get_session(worker_id)["parent_session_id"] == "parent"
            assert db.request_cost_budget(worker_id)["reserved_microusd"] == int(limit * 1000000)
            assert all(request["model"] == "budget-model" for request in server.main_requests())
            if expected_requests == 2:
                assert entry["status"] == "completed" and entry["summary"] == "CONTRACTED-WORKER"
            else:
                assert entry["status"] != "completed"
        finally:
            parent.close()
            db.close()
