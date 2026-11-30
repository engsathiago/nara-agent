"""Native routed dispatch owns grants, journal replay and bounded parallel admission."""

import copy
import hashlib
import json
import threading

import pytest

from agent.delegation_provider import DelegationProvider


class Routes(DelegationProvider):
    name = "fixture-scoped"
    display_name = "Fixture scoped"

    def __init__(self, routes):
        self.routes = routes

    def route_task(self, task, config):
        return copy.deepcopy(self.routes[task["index"]])


@pytest.fixture
def dispatch(tmp_path, monkeypatch):
    import nara_yaml as yaml
    from nara_state import SessionDB
    from run_agent import AIAgent
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    from tests.e2e.core.history._helpers import OFFLINE_CONFIG, NO_BACKGROUND_REVIEW

    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    monkeypatch.setenv("NARA_SINGLE_QUERY_SESSION", "1")
    config = {"backend": "fixture-scoped", "max_iterations": 4, "max_concurrent_children": 2}
    settings = {"plugins": {"entries": {"mission_control": {"settings": {"specialist_delegation": False}}}}}
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({"delegation": config, **settings}) + OFFLINE_CONFIG + NO_BACKGROUND_REVIEW)
    store = TemporalMemoryStore(tmp_path / "memories/nara-temporal.db")
    routes = []
    for index in range(2):
        key = f"record-{index}"
        store.add(f"content-{index}", memory_id=key, layer="semantic", source_type="fixture", source_ref="fixture", status="active")
        routes.append({"provider": "custom", "model": f"fixture-{index}", "base_url": "http://127.0.0.1:11434/v1",
                       "worker_profile": {"version": 1, "toolsets": ["terminal"], "max_iterations": 3},
                       "scoped_execution": {"version": 1, "backend": "ollama-local-terminal", "memory_ids": [key],
                       "terminal": {"image": "python@sha256:" + "0" * 64, "docker_host": "unix:///fixture.sock"}}})
    monkeypatch.setattr("tools.delegate_tool_routes._active_provider", lambda _: Routes(routes))
    monkeypatch.setattr("tools.delegate_tool._load_config", lambda: config)
    probes = []
    monkeypatch.setattr("tools.delegate_memory_reader._verify_model", lambda model, **kw: probes.append((model, kw)))
    def host_child(*args, **kwargs):
        pytest.fail("scoped route constructed a host child")
    monkeypatch.setattr("tools.delegate_tool._build_child_agent", host_child)
    db = SessionDB(db_path=tmp_path / "state.db")
    parent = AIAgent(provider="custom", model="parent", base_url="http://127.0.0.1:1/v1", api_key="fixture",
                     session_db=db, session_id="scoped-parent", enabled_toolsets=["terminal", "delegation"],
                     prefill_messages=[{"role": "user", "content": "PARENT-PRIVATE"}], quiet_mode=True,
                     skip_background_review=True, platform="cli")
    tasks = [{"goal": f"Read the assigned unique record for task {i}.", "context": f"instructions-{i}"} for i in range(2)]
    def invoke(call="call", work=None, **extra):
        return json.loads(parent._invoke_tool("delegate_task", {"tasks": work or tasks, **extra}, "turn", tool_call_id=call))
    try:
        yield invoke, parent, routes, config, probes, tasks, store
    finally:
        parent.close()
        db.close()


def test_parallel_grants_and_immutable_replay(dispatch, monkeypatch):
    invoke, _parent, _routes, _config, probes, tasks, store = dispatch
    barrier = threading.Barrier(2)
    observations = []
    def run(broker, grant, model, steps, terminal, port, *, instructions):
        barrier.wait(timeout=10)
        key, = grant.memory_ids
        item = broker.read(grant, key)
        other = "record-1" if key == "record-0" else "record-0"
        assert broker.read(grant, other) == {"error": "unavailable"}
        observations.append((grant.worker_id, model, instructions, steps, port))
        broker.revoke(grant)
        return {"status": "completed", "worker_id": grant.worker_id, "summary": item["content"], "api_calls": 2,
                "read_evidence": {key: hashlib.sha256(item["content"].encode()).hexdigest()}}
    monkeypatch.setattr("tools.delegate_scoped_terminal.run_terminal_worker", run)
    first = invoke()
    assert [r["summary"] for r in first["results"]] == ["content-0", "content-1"]
    assert len(observations) == len({r[0] for r in observations}) == 2
    assert {r[1:] for r in observations} == {(f"fixture-{i}", f"instructions-{i}", 3, 11434) for i in range(2)}
    replay = invoke()
    assert all(r["replayed"] and r["new_api_calls"] == 0 for r in replay["results"])
    assert len(probes) == len(observations) == 2
    changed = copy.deepcopy(tasks)
    changed[0]["context"] += " changed"
    assert "another plan" in invoke(work=changed)["error"]
    store.reject("record-0")
    assert "summary" not in invoke()["results"][0]


@pytest.mark.parametrize("mutation", ["mixed", "mixed_invalid", "credential", "fallback", "remote", "tools", "cost"])
def test_incompatible_routes_refuse_before_admission(dispatch, monkeypatch, mutation):
    invoke, parent, routes, config, probes, _tasks, _store = dispatch
    changes = {
        "mixed": lambda: routes[0].pop("scoped_execution"),
        "mixed_invalid": lambda: (routes[0].pop("scoped_execution"), routes[1]["scoped_execution"].update(version=9)),
        "credential": lambda: routes[0].update(api_key="synthetic-secret"),
        "fallback": lambda: config.update(fallback_providers=[{"provider": "custom", "model": "other"}]),
        "remote": lambda: routes[0].update(base_url="https://example.com/v1"),
        "tools": lambda: parent.valid_tool_names.discard("terminal"),
        "cost": lambda: config.update(max_worker_cost_usd=.01, worker_request_cost_contracts={"fixture": {}}),
    }
    changes[mutation]()
    def run(*args, **kwargs):
        pytest.fail("invalid scoped batch started a worker")
    monkeypatch.setattr("tools.delegate_scoped_terminal.run_terminal_worker", run)
    result = invoke()
    assert result.get("error") and result.get("worker_api_calls") == 0
    assert not probes


def test_admission_without_receipt_never_reinfers(dispatch, monkeypatch):
    invoke, _parent, _routes, _config, probes, _tasks, _store = dispatch
    attempted = []
    def lost_receipt(broker, grant, *args, **kwargs):
        attempted.append(grant.worker_id)
        raise RuntimeError("fixture lost receipt")
    monkeypatch.setattr("tools.delegate_scoped_terminal.run_terminal_worker", lost_receipt)
    first = invoke()
    assert all(row["status"] == "indeterminate" and row["api_calls"] is None for row in first["results"])
    replay = invoke()
    assert all(row["status"] == "indeterminate" and row["new_api_calls"] == 0 for row in replay["results"])
    assert len(attempted) == len(probes) == 2
