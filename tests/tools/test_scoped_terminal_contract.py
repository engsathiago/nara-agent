"""Opt-in terminal grants keep durable identity and do not forward the owner's environment."""

import json
import os
from pathlib import Path
import subprocess
import sys
import selectors

import pytest

from tools.delegate_memory_journal import WorkerJournal
from tools.delegate_scoped_terminal import _environment, validate_terminal


@pytest.mark.parametrize("backend", ["ollama-local-text", "ollama-local-terminal"])
def test_scoped_workers_refuse_cost_cap_even_with_other_route_contract(tmp_path, monkeypatch, backend):
    from run_agent import AIAgent
    from nara_state import SessionDB
    from tests.fakes.fake_llm_provider import FakeLLMServer, Text
    from tests.agent.test_request_cost_budget import contract

    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    with FakeLLMServer([Text("must not execute")]) as server:
        cfg = {"max_worker_cost_usd": .01, "worker_request_cost_contracts": contract(server.base_url),
               "scoped_memory_workers": {"session_id": "parent", "backend": backend, "model": "fixture",
                                         "workers": {"read": {"memory_ids": ["one"],
                                         "toolsets": ["terminal" if backend.endswith("terminal") else "memory_get"]}}}}
        monkeypatch.setattr("tools.delegate_tool._load_config", lambda: cfg)
        db = SessionDB(db_path=tmp_path / "state.db")
        parent = AIAgent(provider="custom", base_url=server.base_url, api_key="fixture", model="parent-model",
                         session_db=db, session_id="parent", quiet_mode=True, platform="cli",
                         enabled_toolsets=["delegation"], skip_background_review=True)
        try:
            receipt = json.loads(parent._invoke_tool("delegate_task", {"goal": "read"}, "task", tool_call_id="capped"))
            assert receipt["reason"] == "worker_cost_bound_unknown"
            assert receipt["worker_api_calls"] == 0 and not server.main_requests()
        finally:
            parent.close()
            db.close()


def test_dispatch_identity_includes_terminal_and_keeps_text_receipts(tmp_path):
    plans = [("goal", ("record",))]
    text = WorkerJournal(tmp_path, "session", "call", plans, "model", 4)
    assert text.existing(0, claim=True) is None
    text.finish(0, {"status": "completed", "summary": "text-result"})
    assert WorkerJournal(tmp_path, "session", "call", plans, "model", 4).existing(0)["summary"] == "text-result"
    execution = {"backend": "ollama-local-terminal", "terminal": {"image": "image", "docker_host": "unix:///fixture"}}
    with pytest.raises(ValueError, match="another plan"):
        WorkerJournal(tmp_path, "session", "call", plans, "model", 4, execution)
    WorkerJournal(tmp_path, "session", "terminal", plans, "model", 4, execution)
    execution["terminal"]["image"] = "changed-image"
    with pytest.raises(ValueError, match="another plan"):
        WorkerJournal(tmp_path, "session", "terminal", plans, "model", 4, execution)


@pytest.mark.platforms("macos", "linux")
def test_fresh_worker_process_sees_only_its_profile(tmp_path, monkeypatch):
    original = tmp_path / "owner"
    original.mkdir()
    monkeypatch.setenv("NARA_HOME", str(original))
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-owner-key")
    monkeypatch.setenv("ARBITRARY_PARENT_SECRET", "synthetic-extra-key")
    monkeypatch.setenv("TERMINAL_ENV", "local")
    monkeypatch.setenv("NARA_KANBAN_TASK", "owner-task")
    home = tmp_path / "child"
    home.mkdir()
    env = _environment(home, {"docker_host": "unix:///fixture.sock"}, "/fixture/bin/docker")
    body = "import os,json;print(json.dumps(dict(os.environ)))"
    result = subprocess.run([sys.executable, "-c", body], env=env, cwd=home, text=True,
                            capture_output=True, timeout=10, check=True)
    observed = json.loads(result.stdout)
    assert Path(observed["NARA_HOME"]) == home / "profile"
    assert Path(observed["HOME"]) == home
    assert observed["DOCKER_HOST"] == "unix:///fixture.sock"
    assert all(key not in observed for key in ("OPENAI_API_KEY", "ARBITRARY_PARENT_SECRET", "TERMINAL_ENV", "NARA_KANBAN_TASK"))
    assert not (original / "state.db").exists()


@pytest.mark.parametrize("settings", [None, {}, {"image": "python:latest", "docker_host": "unix:///fixture"},
    {"image": "python@sha256:" + "0" * 64, "docker_host": "tcp://localhost:2375"},
    {"image": "python@sha256:" + "0" * 64, "docker_host": "unix:///fixture", "volumes": ["/:/host"]}])
def test_invalid_terminal_profile_never_admitted(settings):
    with pytest.raises(ValueError):
        validate_terminal(settings)


@pytest.mark.platforms("macos", "linux")
def test_owner_pipe_unwinds_a_blocked_worker_before_input_is_released(tmp_path):
    owner_read, owner_write = os.pipe()
    marker = tmp_path / "finally.txt"
    code = """import sys
from pathlib import Path
from tools.delegate_scoped_terminal_worker import _owner_lifetime, OwnerDisconnected
try:
    with _owner_lifetime(int(sys.argv[1])):
        try:
            print('armed', flush=True)
            sys.stdin.buffer.read()
        finally:
            Path(sys.argv[2]).write_text('cleanup reached')
except OwnerDisconnected:
    raise SystemExit(125)
"""
    proc = subprocess.Popen([sys.executable, "-c", code, str(owner_read), str(marker)], pass_fds=(owner_read,),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    os.close(owner_read)
    try:
        with selectors.DefaultSelector() as ready:
            ready.register(proc.stdout, selectors.EVENT_READ)
            assert ready.select(timeout=10), "worker did not arm the lifetime guard"
        assert proc.stdout.readline() == b"armed\n"
        os.close(owner_write)
        owner_write = None
        assert proc.wait(timeout=10) == 125
        assert marker.read_text(encoding="utf-8-sig") == "cleanup reached"
    finally:
        if owner_write is not None:
            os.close(owner_write)
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        proc.stdin.close()
        proc.stdout.close()
        proc.stderr.close()


@pytest.mark.platforms("macos", "linux")
def test_unconfirmed_cleanup_returns_no_answer_or_invented_usage(tmp_path, monkeypatch):
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    from tools.delegate_memory_reader import MemoryBroker
    from tools import delegate_scoped_terminal as terminal
    store = TemporalMemoryStore(tmp_path / "memories/nara-temporal.db")
    store.add("synthetic", memory_id="one", layer="semantic", source_type="fixture", source_ref="fixture", status="active")
    broker = MemoryBroker(tmp_path)
    grant = broker.issue("session", "goal", ["one"])
    def unavailable(*_):
        raise terminal.CleanupUnconfirmed("fixture daemon unavailable")
    monkeypatch.setattr(terminal, "_supervise", unavailable)
    result = terminal.run_terminal_worker(broker, grant, "fixture", 2,
        {"image": "python@sha256:" + "0" * 64, "docker_host": "unix:///fixture"}, 11434)
    assert result["status"] == "indeterminate" and result["cleanup_status"] == "unknown"
    assert result["api_calls"] is None and result["inference_status"] == "unknown"
    assert "summary" not in result and grant not in broker.active
