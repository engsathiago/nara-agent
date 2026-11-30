"""Real child HTTP execution supplies evidence without treating completion as verification."""

import hashlib
import json

import pytest

from agent.delegation_provider import DelegationProvider
from tests.fakes.fake_llm_provider import FakeLLMServer, Text, ToolCall, Error
from tests.plugins.mission_control.test_specialist_dispatch_runtime import _runtime_home
from tests.tools import test_routed_scoped_workers

dispatch = test_routed_scoped_workers.dispatch


class EvidenceRoute(DelegationProvider):
    name = "fixture-evidence"
    display_name = "Evidence fixture"

    def __init__(self, route):
        self.route = route

    def route_task(self, task, config):
        return dict(self.route)


@pytest.mark.parametrize("fallback,answer", [(False, "51"), (True, "51"), (False, "api_key=sk-test-sensitive-value")])
def test_real_child_loop_records_actual_attempts_and_narrow_observers(tmp_path, monkeypatch, fallback, answer):
    from nara_cli.plugins import PluginContext, PluginManifest
    from nara_state import SessionDB
    from run_agent import AIAgent

    issued = False
    def reply(request):
        nonlocal issued
        body = request.get("body", request)
        if body["model"] == "child-model":
            return Error(400, "fixture rejected primary") if fallback else Text(answer)
        if body["model"] == "fallback-model":
            return Text("51")
        if not issued:
            issued = True
            return ToolCall("delegate_task", {"tasks": [{"goal": "Compute fixture arithmetic", "context": "EXACT CONTEXT"}]})
        return Text("Leader received the output.")

    with FakeLLMServer(reply) as server:
        home, manager = _runtime_home(tmp_path, monkeypatch, server.base_url)
        with (home / "config.yaml").open("a") as settings:
            settings.write("tools:\n  tool_search:\n    enabled: 'on'\n    defer: [process_manage]\n")
        monkeypatch.setenv("NARA_SINGLE_QUERY_SESSION", "1")
        route = {"model": "child-model", "provider": "custom", "base_url": server.base_url,
                 "api_key": "fixture-key", "observation_context": {"version": 1, "binding_token": "opaque-token"}}
        if fallback:
            route["fallback_providers"] = [{"model": "fallback-model", "provider": "custom",
                                           "base_url": server.base_url, "api_key": "fixture-key"}]
        monkeypatch.setattr("tools.delegate_tool_routes._active_provider", lambda _: EvidenceRoute(route))
        observations, narrow = [], []
        environments = []
        capabilities_seen = []
        ctx = PluginContext(PluginManifest(name="evidence-fixture", key="evidence-fixture"), manager)
        ctx.register_hook("pre_tool_call", lambda tool_name, execution_environment: environments.append(execution_environment)
                          if tool_name == "delegate_task" else None)
        ctx.register_hook("pre_tool_call", lambda tool_name, execution_capabilities: capabilities_seen.append(execution_capabilities)
                          if tool_name == "delegate_task" else None)
        ctx.register_hook("subagent_execution", lambda phase, execution: observations.append((phase, execution)))
        ctx.register_hook("subagent_execution", lambda phase, worker_id: narrow.append((phase, worker_id)))
        db = SessionDB(db_path=home / "state.db")
        parent = AIAgent(provider="custom", model="parent-model", base_url=server.base_url, api_key="fixture-key",
                         session_db=db, session_id="evidence-parent", enabled_toolsets=["delegation", "terminal"],
                         quiet_mode=True, platform="cli", max_iterations=3, skip_background_review=True)
        try:
            result = parent.run_conversation("Delegate the arithmetic fixture.")
            assert result["completed"]
            start = next(row for phase, row in observations if phase == "start")
            stop = next(row for phase, row in observations if phase == "stop")
            assert start["outcome"] is None
            assert environments[0]["status"] == "known"
            assert start["execution_environment"] == stop["execution_environment"] == environments[0]
            assert start["execution_capabilities"] == stop["execution_capabilities"] == capabilities_seen[0]
            assert capabilities_seen[0]["status"] == "known" and "terminal" in capabilities_seen[0]["tools"]
            assert stop["identity"]["tool_call_id"] == "call_fake_1"
            assert stop["identity"]["task_index"] == 0
            assert stop["observation_context"] == route["observation_context"]
            assert stop["input"]["context_sha256"] == hashlib.sha256(b"EXACT CONTEXT").hexdigest()
            summary = stop["outcome"]["summary"]
            if answer == "51":
                assert summary == answer
            else:
                assert "sk-test-sensitive-value" not in summary
            assert not stop["outcome"]["answer_verified"]
            assert stop["outcome"]["summary_redacted"] is (answer != "51")
            assert stop["outcome"]["summary_sha256"] == hashlib.sha256(summary.encode()).hexdigest()
            assert stop["route"]["provenance"] == "observed_attempts"
            attempts = stop["route"]["attempts"]
            assert [row["model"] for row in attempts] == (["child-model", "fallback-model"] if fallback else ["child-model"])
            assert [row["status"] for row in attempts] == (["error", "response"] if fallback else ["response"])
            urls = [server.base_url, server.base_url + "/"] if fallback else [server.base_url]
            assert [row["endpoint_sha256"] for row in attempts] == [hashlib.sha256(url.encode()).hexdigest() for url in urls]
            assert all(row["provider"] == "custom" for row in attempts)
            assert attempts[-1]["response_model"] == "fake-model"
            assert "terminal" in stop["runtime"]["tools"]
            actual = stop["runtime"]["callable_surface"]
            assert actual["status"] == "known" and "process_manage" in actual["tools"]
            assert "process_manage" not in stop["runtime"]["tools"] and "tool_call" in stop["runtime"]["tools"]
            assert stop["runtime"]["tools_basis"] == "observed_request"
            assert stop["outcome"]["cost_status"] == "unknown"
            assert stop["outcome"]["usage"] is None if fallback else stop["outcome"]["usage"]["output_tokens"] == 20
            assert [(phase, row["identity"]["worker_id"]) for phase, row in observations] == narrow
            assert "fixture-key" not in json.dumps(stop)
        finally:
            parent.close()
            db.close()
            manager.unload()


def test_output_evidence_marks_transformed_and_missing_usage():
    from tools.delegate_execution_payload import payload
    metadata = {"worker_kind": "delegate", "parent_session_id": "p", "worker_id": "w", "child_session_id": "c"}
    evidence = {"provenance": "observed_attempts", "truncated": False, "attempts": [
        {"status": "response", "usage": {"input_tokens": 5, "output_tokens": None}}]}
    result = {"summary": "api_key=sk-test-sensitive-value " + "x" * 17000, "cost_usd": 10, "cost_status": "unpriced"}
    outcome = payload(metadata, None, evidence=evidence, result=result, status="completed", stopped=True)["outcome"]
    assert outcome["summary_redacted"] and outcome["summary_truncated"]
    assert len(outcome["summary"].encode()) <= 64000
    assert outcome["summary_sha256"] == hashlib.sha256(outcome["summary"].encode()).hexdigest()
    assert outcome["usage"] == {"input_tokens": 5, "output_tokens": None, "cache_read_tokens": None, "cache_write_tokens": None}
    assert outcome["cost_usd"] is None and outcome["cost_status"] == "unknown"


@pytest.mark.parametrize("opaque", ["model supplied", {"large": "x" * 16385}, {"invalid": float("nan")}])
def test_invalid_backend_observation_contract_never_builds_a_child(dispatch, monkeypatch, opaque):
    invoke, _parent, routes, _config, probes, _tasks, _store = dispatch
    routes[0]["observation_context"] = opaque
    routes[1]["observation_context"] = opaque
    result = invoke()
    assert "error" in result
    assert not probes


def test_scoped_observation_contract_is_frozen_with_envelope_and_replay_does_not_observe(dispatch, monkeypatch):
    invoke, _parent, routes, _config, probes, _tasks, _store = dispatch
    for route in routes:
        route["observation_context"] = {"binding_token": "frozen"}
    runs = []
    def run(broker, grant, model, steps, terminal, port, *, instructions):
        runs.append(grant.worker_id)
        broker.revoke(grant)
        return {"status": "completed", "worker_id": grant.worker_id, "summary": "fixture", "api_calls": 1}
    monkeypatch.setattr("tools.delegate_scoped_terminal.run_terminal_worker", run)
    first = invoke()
    assert len(runs) == 2 and len(probes) == 2
    replay = invoke()
    assert len(runs) == 2 and len(probes) == 2
    assert all(row["replayed"] for row in replay["results"])
    routes[0]["observation_context"] = {"binding_token": "changed"}
    changed = invoke()
    assert "error" in changed and len(runs) == 2
    assert first["results"][0]["status"] == "completed"


def test_scoped_changed_capability_refuses_before_probe_or_admission(dispatch, monkeypatch):
    from agent.delegation_environment import execution_snapshot, bound_execution_snapshot
    from toolsets import TOOLSETS
    _invoke, parent, _routes, _config, probes, tasks, _store = dispatch
    monkeypatch.setitem(TOOLSETS, "fixture-process", {"tools": ["process_manage"]})
    parent._cached_system_prompt_static = "Fixture rendered stable prefix"
    snapshot = execution_snapshot(parent)
    assert snapshot[1]["status"] == "known" and "terminal" in snapshot[1]["tools"]
    with bound_execution_snapshot(parent, "call", snapshot):
        parent.disabled_toolsets = [*parent.disabled_toolsets, "fixture-process"]
        result = json.loads(parent._invoke_tool('delegate_task', {'tasks': tasks}, 'turn',
                                               tool_call_id='call', pre_tool_block_checked=True))
    assert "changed before child admission" in result["error"]
    assert not probes
