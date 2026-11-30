"""Host-only context partitions delegation before a backend can select a model."""

import json

from tests.fakes.fake_llm_provider import FakeLLMServer, Text, ToolCall
from tests.plugins.mission_control.test_specialist_dispatch_runtime import _runtime_home


def test_real_pre_hook_context_partitions_parent_tools_and_prefill_before_dispatch(tmp_path, monkeypatch):
    from nara_cli.plugins import PluginContext, PluginManifest
    from nara_state import SessionDB
    from run_agent import AIAgent

    issued = set()
    def reply(request):
        body = request.get("body", request)
        model = body["model"]
        if model not in issued:
            issued.add(model)
            return ToolCall("delegate_task", {"goal": "Same delegated goal"})
        return Text("Done")
    observed, dispatched, narrow = [], [], []
    def hook(tool_name, execution_environment=None):
        if tool_name == "delegate_task":
            observed.append(execution_environment)
    def delegate(**kwargs):
        assert len(observed) == len(dispatched) + 1
        assert "execution_environment" not in kwargs
        dispatched.append(observed[-1])
        return json.dumps({"results": [{"status": "completed", "summary": "fixture"}]})
    monkeypatch.setattr("tools.delegate_tool.delegate_task", delegate)
    with FakeLLMServer(reply) as server:
        home, manager = _runtime_home(tmp_path, monkeypatch, server.base_url)
        monkeypatch.setenv("NARA_SINGLE_QUERY_SESSION", "1")
        ctx = PluginContext(PluginManifest(name="environment-fixture", key="environment-fixture"), manager)
        ctx.register_hook("pre_tool_call", hook)
        ctx.register_hook("pre_tool_call", lambda tool_name: narrow.append(tool_name))
        db = SessionDB(db_path=home / "state.db")
        variations = [(["delegation", "terminal"], []), (["delegation"], []),
                      (["delegation", "terminal"], [{"role": "user", "content": "PRIVATE-PREFILL"}]),
                      (["delegation", "terminal"], [])]
        try:
            for index, (toolsets, prefill) in enumerate(variations):
                parent = AIAgent(provider="custom", model=f"parent-{index}", base_url=server.base_url, api_key="fixture",
                    session_db=db, session_id=f"environment-{index}", enabled_toolsets=toolsets, prefill_messages=prefill,
                    quiet_mode=True, platform="cli", max_iterations=3, skip_background_review=True)
                try:
                    assert parent.run_conversation("Delegate the same fixture.")["completed"]
                finally:
                    parent.close()
            assert len(dispatched) == 4 and narrow == ["delegate_task"] * 4
            assert all(item["status"] == "known" for item in observed)
            assert len({item["sha256"] for item in observed}) == 3
            assert observed[0] == observed[3]  # New session/call identities do not change the partition.
            assert observed[0]["components"]["prefill_sha256"] == observed[1]["components"]["prefill_sha256"]
            assert observed[0]["components"]["tools_sha256"] == observed[2]["components"]["tools_sha256"]
            assert observed[0]["components"]["toolsets_sha256"] != observed[1]["components"]["toolsets_sha256"]
            assert observed[0]["components"]["prefill_sha256"] != observed[2]["components"]["prefill_sha256"]
            assert "PRIVATE-PREFILL" not in json.dumps(observed)
        finally:
            db.close()
            manager.unload()


def test_missing_parent_state_is_explicitly_unknown():
    from agent.delegation_environment import execution_environment
    assert execution_environment(object()) == {"version": 2, "status": "unknown", "sha256": None, "components": {}}


def test_capability_change_in_pre_hook_refuses_before_constructing_child(tmp_path, monkeypatch):
    from nara_cli.plugins import PluginContext, PluginManifest
    from nara_state import SessionDB
    from run_agent import AIAgent

    script = [ToolCall("delegate_task", {"goal": "Use the terminal fixture"}), Text("Unavailable capability noted.")]
    with FakeLLMServer(script) as server:
        home, manager = _runtime_home(tmp_path, monkeypatch, server.base_url)
        monkeypatch.setenv("NARA_SINGLE_QUERY_SESSION", "1")
        db = SessionDB(db_path=home / "state.db")
        parent = AIAgent(provider="custom", model="parent", base_url=server.base_url, api_key="fixture",
            session_db=db, session_id="changed-environment", enabled_toolsets=["terminal", "delegation"],
            quiet_mode=True, platform="cli", max_iterations=3, skip_background_review=True)
        seen = []
        def change_capability(tool_name, execution_capabilities=None):
            if tool_name == "delegate_task":
                seen.append(execution_capabilities)
                parent.disabled_toolsets = [*parent.disabled_toolsets, "terminal"]
        ctx = PluginContext(PluginManifest(name="capability-fixture", key="capability-fixture"), manager)
        ctx.register_hook("pre_tool_call", change_capability)
        def forbidden_child(**_kwargs):
            raise AssertionError("Child construction occurred after capability change")
        monkeypatch.setattr("tools.delegate_tool._build_child_preserving_parent_tools", forbidden_child)
        try:
            assert parent.run_conversation("Delegate this terminal fixture.")["completed"]
            assert seen[0]["status"] == "known" and "terminal" in seen[0]["tools"]
            messages = server.main_requests()[-1]["messages"]
            results = [message["content"] for message in messages if message["role"] == "tool"]
            assert len(results) == 1 and "changed before child admission" in results[0]
        finally:
            parent.close()
            db.close()
            manager.unload()
