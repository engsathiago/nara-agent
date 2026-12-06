"""Two worker grants in one profile through the production delegate_task entry point."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
from nara_state import SessionDB
from run_agent import AIAgent
from tools import delegate_memory_reader as reader
from tools.delegate_tool import delegate_task


def test_two_children_read_only_their_grants(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    store = TemporalMemoryStore(tmp_path / "memories" / "nara-temporal.db")
    values = ["SYNTHETIC-PURPLE", "SYNTHETIC-GREEN"]
    ids = [store.add(value, layer="semantic", source_type="fixture", source_ref="fixture",
                     status="active")["memory_id"] for value in values]
    goals = ["Read the purple record", "Read the green record"]
    profiles = {goal: {"toolsets": ["memory_get"], "memory_ids": [key]}
                for goal, key in zip(goals, ids)}
    config = {"session_id": "memory-parent", "backend": "ollama-local-text",
              "model": "fixture", "workers": profiles}
    delegation = {"scoped_memory_workers": config, "max_iterations": 4}
    monkeypatch.setattr("tools.delegate_tool._load_config", lambda: delegation)
    wire = []

    class Peer(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/api/show":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"model_info":{"general.architecture":"fixture"},'
                                 b'"modelfile":"FROM fixture", "details":{"format":"gguf"}}')
                return
            assert self.path == "/api/chat"
            assert "tools" not in payload and "Authorization" not in self.headers
            messages = payload["messages"]
            instruction = json.loads(messages[1]["content"])
            index = goals.index(instruction["goal"])
            wire.append((index, messages))
            actions = [{"get": 1}, {"get": ids[1-index]}, {"answer": "finished"}]
            action = actions[(len(messages) - 2) // 2]
            encoded = json.dumps({"message": {"content": json.dumps(action)}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Peer)
    monkeypatch.setattr(reader, "_OLLAMA_PORT", server.server_port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    db = SessionDB(db_path=tmp_path / "state.db")
    parent = AIAgent(provider="custom", base_url="http://127.0.0.1:1/v1", api_key="fixture",
                     model="fixture-parent", session_db=db, session_id="memory-parent",
                     platform="cli", quiet_mode=True, skip_background_review=True)
    try:
        tasks = [{"goal": goal} for goal in goals]
        def dispatch(call_id):
            return json.loads(parent._invoke_tool("delegate_task", {"tasks": tasks}, "turn", tool_call_id=call_id))

        results = dispatch("envelope-one")["results"]
        replayed = dispatch("envelope-one")["results"]
        assert [r["worker_id"] for r in replayed] == [r["worker_id"] for r in results]
        assert all(r["replayed"] and r["new_api_calls"] == 0 for r in replayed)
        assert len(wire) == 6
        assert len({result["worker_id"] for result in results}) == 2
        for index, result in enumerate(results):
            assert result["status"] == "completed" and result["api_calls"] == 3
            assert result["reads"] == ["allowed", "denied"]
            assert list(result["read_evidence"]) == [ids[index]]
            assert result["answer_verified"] is False
            final = [messages for worker, messages in wire if worker == index][-1]
            assert values[index] in json.dumps(final)
            assert values[1-index] not in json.dumps(final)
            assert json.loads(final[-1]["content"]) == {"error": "unavailable"}

        fresh = dispatch("envelope-two")["results"]
        assert set(r["worker_id"] for r in fresh).isdisjoint(r["worker_id"] for r in results)
        store.reject(ids[0])
        invalidated = dispatch("envelope-one")["results"]
        assert invalidated[0]["status"] == "error" and "summary" not in invalidated[0]
        assert invalidated[1]["replayed"]
        profiles[goals[0]]["memory_ids"] = [ids[1]]
        assert "another plan" in dispatch("envelope-one")["error"]
        profiles[goals[0]]["memory_ids"] = [ids[0]]
        for incompatible in ("file", "terminal", "session_search", "mcp-arbitrary", "delegation"):
            profiles[goals[1]]["toolsets"] = [incompatible]
            denied = json.loads(delegate_task(tasks=tasks, parent_agent=parent))
            assert denied["worker_api_calls"] == 0 and "only memory_get" in denied["error"]
        profiles[goals[1]]["toolsets"] = ["memory_get"]
        config["backend"] = "native"
        assert json.loads(delegate_task(tasks=tasks, parent_agent=parent))["worker_api_calls"] == 0
        config["backend"] = "ollama-local-text"
        delegation["fallback_providers"] = [{"provider": "fixture"}]
        assert json.loads(delegate_task(tasks=tasks, parent_agent=parent))["worker_api_calls"] == 0
        assert len(wire) == 12
    finally:
        parent.close()
        db.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_private_grant_reentry_revocation_and_expiry(tmp_path, monkeypatch):
    from dataclasses import replace

    store = TemporalMemoryStore(tmp_path / "memories" / "nara-temporal.db")
    key = store.add("local fixture", layer="semantic", source_type="fixture",
                    source_ref="local", status="active")["memory_id"]
    broker = reader.MemoryBroker(tmp_path)
    grant = broker.issue("parent", "mission", [key])
    assert broker.read(grant, key)["content"] == "local fixture"
    assert broker.read(grant, "other") == {"error": "unavailable"}
    with pytest.raises(PermissionError):
        broker.read(replace(grant), key)
    with pytest.raises(PermissionError):
        reader.MemoryBroker(tmp_path).read(grant, key)
    broker.revoke(grant)
    with pytest.raises(PermissionError):
        broker.read(grant, key)
    later = broker.issue("parent", "mission", [key])
    monkeypatch.setattr(reader.time, "monotonic", lambda: later.expires)
    with pytest.raises(PermissionError):
        broker.read(later, key)


def test_failure_and_interrupt_revoke_handle(tmp_path, monkeypatch):
    broker = reader.MemoryBroker(tmp_path)
    grant = broker.issue("parent", "mission", ["one"])

    def fail(*args):
        raise OSError("synthetic interruption")

    monkeypatch.setattr(reader, "_chat", fail)
    result = reader._run(broker, grant, "fixture", 2)
    assert result["status"] == "error" and result["api_calls"] == 1
    assert grant not in broker.active
    stopped = reader.MemoryBroker(tmp_path, lambda: True)
    cancelled = stopped.issue("parent", "mission", ["one"])
    result = reader._run(stopped, cancelled, "fixture", 2)
    assert result["status"] == "error" and result["api_calls"] == 0
    assert cancelled not in stopped.active


def test_remote_model_metadata_refused(monkeypatch):
    monkeypatch.setattr(reader, "_post", lambda *args: {
        "remote_host": "fixture", "model_info": {"general.architecture": "fixture"}})
    with pytest.raises(ValueError, match="installed local model"):
        reader._verify_model("local-looking-alias")


@pytest.mark.parametrize('model', ['gpt-oss:120b-cloud', 'glm-5.4:cloud', 'unmarked-alias'])
def test_cloud_or_unproven_stub_cannot_enter_local_scoped_worker(monkeypatch, model):
    # Current Ollama Cloud /api/show can omit remote_host and remote_model while
    # still reporting a full model_info architecture; it has no local Modelfile.
    monkeypatch.setattr(reader, '_post', lambda *args: {
        'model_info': {'general.architecture': 'gptoss'},
        'details': {'format': ''}, 'capabilities': ['completion', 'tools']})
    with pytest.raises(ValueError, match='installed local model'):
        reader._verify_model(model)


def test_summary_requires_an_observed_read(tmp_path, monkeypatch):
    broker = reader.MemoryBroker(tmp_path)
    grant = broker.issue("parent", "mission", ["one"])
    monkeypatch.setattr(reader, "_chat", lambda *args: '{"answer":"unverified"}')
    result = reader._run(broker, grant, "fixture", 2)
    assert result["status"] == "error" and result["reads"] == []
    assert result["api_calls"] == 2 and "summary" not in result
