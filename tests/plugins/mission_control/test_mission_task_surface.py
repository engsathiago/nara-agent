"""A chat mission can request a real Kanban task without duplicate effects."""

from __future__ import annotations

import json
import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

from plugins.mission_control.store import MissionStore


def _write_report_profile(home, name, model="fixture-writer"):
    profile = home / "profiles" / name
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "profile.yaml").write_text("description: Write report\n", encoding="utf-8")
    (profile / "config.yaml").write_text(
        f"model: {{provider: ollama, default: {model}}}\n", encoding="utf-8")


def _list_worker_profiles():
    from nara_cli.plugins import PluginContext, PluginManager, PluginManifest

    return PluginContext(PluginManifest(name="mission_control"), PluginManager()).list_kanban_worker_profiles()


def test_chat_task_uses_bound_mission_and_canonical_kanban(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from model_tools import handle_function_call
    from nara_cli.plugins import discover_plugins
    from tools.registry import discover_builtin_tools

    discover_builtin_tools()
    discover_plugins(force=True)
    started = json.loads(handle_function_call(
        "nara_mission_start", {"objective": "Build report",
                               "completion_criteria": ["report exists"]},
        task_id="turn-1", session_id="session-a", tool_call_id="start-1"))
    assert started["status"] == "running"
    args = {"title": "Write report", "assignee": "default", "body": "Create report.md"}
    result = json.loads(handle_function_call(
        "nara_mission_task_add", args, task_id="turn-2",
        session_id="session-a", tool_call_id="task-1"))
    assert result["status"] == "linked"
    assert result["mission_id"] == started["mission_id"]
    store = MissionStore.open_default()
    mission = store.get(started["mission_id"])
    assert mission.task_states[result["task_id"]] == result["task_status"]
    assert mission.task_requests[result["request_key"]]["spec"]["body"] == "Create report.md"
    from nara_cli.kanban_db import get_task
    from nara_cli.kanban_db_connect import connect_closing

    with connect_closing() as conn:
        canonical_task = get_task(conn, result["task_id"])
    assert canonical_task is not None
    assert canonical_task.title == "Write report"
    assert canonical_task.assignee == "default"

    replay = json.loads(handle_function_call(
        "nara_mission_task_add", args, task_id="turn-2",
        session_id="session-a", tool_call_id="task-1"))
    assert replay == result
    assert [event.event_type for event in store.events(mission.mission_id)].count(
        "mission.task_requested") == 1
    assert [event.event_type for event in store.events(mission.mission_id)].count(
        "mission.task_linked") == 1

    changed = json.loads(handle_function_call(
        "nara_mission_task_add", {**args, "title": "Different"}, task_id="turn-2",
        session_id="session-a", tool_call_id="task-1"))
    assert changed["status"] == "reconcile_required"
    foreign = json.loads(handle_function_call(
        "nara_mission_task_add", args, task_id="turn-2",
        session_id="session-b", tool_call_id="task-2"))
    assert foreign["status"] == "refused"
    unknown_parent = json.loads(handle_function_call(
        "nara_mission_task_add", {**args, "parents": ["not-in-mission"]}, task_id="turn-2",
        session_id="session-a", tool_call_id="task-3"))
    assert unknown_parent["status"] == "refused"
    from nara_cli import kanban_db_dispatch as dispatch

    with connect_closing() as conn:
        tick = dispatch.dispatch_once(conn, spawn_fn=lambda task, workspace, board=None: 42424,
                                      max_spawn=1, reconcile_orphans=False)
    assert [row[0] for row in tick.spawned] == [result["task_id"]]


def test_chat_task_does_not_create_without_runtime_call_identity(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from model_tools import handle_function_call
    from nara_cli.plugins import discover_plugins

    discover_plugins(force=True)
    result = json.loads(handle_function_call(
        "nara_mission_task_add", {"title": "Write", "assignee": "writer", "body": "Do it"},
        task_id="turn-1", session_id="session-a"))
    assert result["status"] == "refused"
    assert MissionStore.open_default().list() == []


def test_owner_receives_cross_profile_board_result_without_duplicate(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(tmp_path))
    _write_report_profile(tmp_path, "report-writer")
    from model_tools import handle_function_call
    from nara_cli.plugins import discover_plugins
    from nara_cli import lifecycle
    from plugins.mission_control.kanban_bridge import reconcile_task_statuses

    discover_plugins(force=True)
    started = json.loads(handle_function_call(
        "nara_mission_start", {"objective": "Build report", "completion_criteria": ["report exists"]},
        task_id="turn-1", session_id="session-a", tool_call_id="start-1"))
    linked = json.loads(handle_function_call(
        "nara_mission_task_add", {"title": "Write report", "body": "Create report.md",
                                  "assignee": "report-writer"},
        task_id="turn-2", session_id="session-a", tool_call_id="task-1"))
    assert linked["status"] == "linked" and linked["assignee"] == "report-writer"
    task_id = linked["task_id"]
    owner_store = MissionStore.open_default()
    assert owner_store.get(started["mission_id"]).task_states[task_id] == "ready"
    request = owner_store.get(started["mission_id"]).task_requests[linked["request_key"]]
    board, key = request["spec"]["board"], request["spec"]["idempotency_key"]
    assert key.startswith("mission:owner:default:")
    from plugins.mission_control.profile_bridge import store_for_task

    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profiles" / "report-writer"))
    assert store_for_task(task_id=task_id, board=board, creation_key=key).path == owner_store.path
    assert store_for_task(task_id=task_id, board=board, creation_key=key + "-forged") is None
    assert store_for_task(task_id=task_id, board=board, profile="default") is None
    monkeypatch.setenv("NARA_HOME", str(tmp_path))

    # Complete through the actual CLI in the assigned profile. Its hook must
    # update the linked owner mission without creating one in its own profile.
    worker_env = {**os.environ, "NARA_HOME": str(tmp_path / "profiles" / "report-writer")}
    worker_env.pop("PYTEST_CURRENT_TEST", None)
    worker_env["NARA_STATE_DB_GUARD_BYPASS"] = "1"
    worker_env["PYTHONPATH"] = str(Path(__file__).resolve().parents[3])
    completed = subprocess.run(
        [sys.executable, "-m", "nara_cli.main", "kanban", "complete", task_id,
         "--result", "Report delivered"],
        env=worker_env, cwd=tmp_path, capture_output=True, text=True, timeout=30, check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert owner_store.get(started["mission_id"]).task_states[task_id] == "done"
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profiles" / "report-writer"))
    assert MissionStore.open_default().get(started["mission_id"]) is None
    monkeypatch.setenv("NARA_HOME", str(tmp_path))

    housekeeping, = lifecycle.invoke_hook("on_gateway_housekeeping")
    assert housekeeping["recovered_task_statuses"] == []
    assert owner_store.get(started["mission_id"]).task_states[task_id] == "done"
    before = len(owner_store.events(started["mission_id"]))
    assert reconcile_task_statuses(owner_store) == []
    assert len(owner_store.events(started["mission_id"])) == before


def test_cross_profile_capped_task_does_not_lose_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(tmp_path))
    _write_report_profile(tmp_path, "report-writer")
    from model_tools import handle_function_call
    from nara_cli.plugins import discover_plugins
    from nara_state_runtime import RuntimeStoreError
    from gateway.session_kanban import _require_mission_budget_bound
    from plugins.mission_control.request_budget import mission_budget_for_task

    discover_plugins(force=True)
    started = json.loads(handle_function_call(
        "nara_mission_start", {"objective": "Build report", "completion_criteria": ["report exists"],
                               "budget_usd": 0.01},
        task_id="turn-1", session_id="session-budget", tool_call_id="start-1"))
    linked = json.loads(handle_function_call(
        "nara_mission_task_add", {"title": "Write report", "body": "Create report.md",
                                  "assignee": "report-writer"},
        task_id="turn-2", session_id="session-budget", tool_call_id="task-1"))
    assert linked["status"] == "linked"
    task_id = linked["task_id"]
    mission = MissionStore.open_default().get(started["mission_id"])
    board = mission.task_requests[linked["request_key"]]["spec"]["board"]

    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profiles" / "report-writer"))
    claim = mission_budget_for_task(task_id=task_id, board=board)
    assert claim == {"mission_id": mission.mission_id, "limit_usd": 0.01}
    with pytest.raises(RuntimeStoreError, match="budget_unavailable"):
        _require_mission_budget_bound(task_id, None, board=board)


@pytest.mark.parametrize("assignee, expected", [
    ("missing-worker-20261203", "does not exist"),
    ("../report-writer", "does not exist"),
    ("report-writer", "not eligible"),
])
def test_chat_task_refuses_invalid_or_ineligible_profiles_before_intent(tmp_path, monkeypatch, assignee, expected):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    _write_report_profile(tmp_path, "report-writer")
    (tmp_path / "config.yaml").write_text(
        "kanban:\n  dispatch_profiles: [default]\n", encoding="utf-8")
    from model_tools import handle_function_call
    from nara_cli.plugins import discover_plugins

    discover_plugins(force=True)
    started = json.loads(handle_function_call(
        "nara_mission_start", {"objective": "Build report",
                               "completion_criteria": ["report exists"]},
        task_id="turn-1", session_id="session-a", tool_call_id="start-1"))
    result = json.loads(handle_function_call(
        "nara_mission_task_add", {"title": "Write report", "assignee": assignee,
                                  "body": "Create report.md"},
        task_id="turn-2", session_id="session-a", tool_call_id="task-1"))
    assert result["status"] == "refused"
    assert expected in result["reason"]
    assert MissionStore.open_default().get(started["mission_id"]).task_requests == {}


def test_active_mission_task_request_guides_tool_search_without_mutation(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from model_tools import handle_function_call
    from nara_cli.plugins import discover_plugins
    from plugins.mission_control.mission_surface import pre_llm_mission_context

    discover_plugins(force=True)
    started = json.loads(handle_function_call(
        "nara_mission_start", {"objective": "Build report",
                               "completion_criteria": ["report exists"]},
        task_id="turn-1", session_id="session-a", tool_call_id="start-1"))
    store = MissionStore.open_default()
    before = [event.event_id for event in store.events(started["mission_id"])]
    hint = pre_llm_mission_context(
        "Crie uma tarefa para a missão ativa e escolha o perfil automaticamente.",
        session_id="session-a")
    assert hint is not None and "nara_mission_task_add" in hint["context"]
    assert "nara_mission_start" not in hint["context"]
    assert [event.event_id for event in store.events(started["mission_id"])] == before


def test_auto_route_freezes_selection_before_dispatch_and_preserves_it_on_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from plugins.mission_control.mission_surface import start_mission_tool
    from plugins.mission_control.mission_task_surface import add_mission_task_tool

    _write_report_profile(tmp_path, "report-writer")
    mission_id = start_mission_tool("Build report", ["report exists"], session_id="chat",
                                    tool_call_id="start")["mission_id"]
    calls = []

    def dispatch(name, args):
        calls.append((name, args))
        assert "routing" not in args
        return "failed transport" if len(calls) == 1 else '{"ok":true,"task_id":"real-id","status":"ready"}'

    def add(assignee=None):
        return add_mission_task_tool("Write report", assignee, "Create report.md", session_id="chat",
                                     tool_call_id="task", dispatch_tool=dispatch,
                                     list_worker_profiles=_list_worker_profiles)

    pending = add()
    assert pending["status"] == "reconcile_required"
    request = MissionStore.open_default().get(mission_id).task_requests[pending["request_key"]]
    assert request["spec"]["routing"]["assignee"] == "report-writer"
    _write_report_profile(tmp_path, "report-writer", model="changed")
    _write_report_profile(tmp_path, "equally-good-writer")

    linked = add()
    assert linked["status"] == "linked"
    assert linked["routing"] == request["spec"]["routing"]
    assert add() == linked
    assert add("report-writer")["status"] == "reconcile_required"
    assert len(calls) == 2 and calls[0] == calls[1]


@pytest.mark.parametrize("allowlist, default, expected_basis", [
    ("[default, report-writer, second-writer]", "default", "configured_default"),
    ("[default]", "''", "active_profile"),
    ("[]", "default", None),
])
def test_auto_route_fallback_respects_dispatch_allowlist(tmp_path, monkeypatch, allowlist, default, expected_basis):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    _write_report_profile(tmp_path, "report-writer")
    _write_report_profile(tmp_path, "second-writer")
    (tmp_path / "config.yaml").write_text(
        f"kanban:\n  default_assignee: {default}\n  dispatch_profiles: {allowlist}\n", encoding="utf-8")
    from plugins.mission_control.mission_task_routing import select_task_profile
    from plugins.mission_control.store import MissionStoreError

    roster = {profile["name"]: profile for profile in _list_worker_profiles()}
    if expected_basis is None:
        with pytest.raises(MissionStoreError, match="eligible default profile"):
            select_task_profile("Write report", "Create report.md", None, roster)
    else:
        result = select_task_profile("Write report", "Create report.md", None, roster)
        assert (result["assignee"], result["basis"]) == ("default", expected_basis)


def test_gateway_chat_starts_mission_then_links_real_task(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    _write_report_profile(tmp_path, "report-writer")
    pytest.importorskip("aiohttp")
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from evals.mission_gateway_start_gate.run import _reply as start_reply
    from evals.mission_gateway_turn_gate.run import _model_server
    from gateway.config import PlatformConfig
    from gateway.platforms.api_server import APIServerAdapter
    from nara_state import SessionDB
    from run_agent import AIAgent

    session_id = "gateway-task-session"
    db = SessionDB(tmp_path / "state.db")
    db.create_session(session_id, "api_server")
    adapter = APIServerAdapter(PlatformConfig(enabled=True, extra={"key": "test-gateway-key-long-enough"}))
    adapter._session_db = db
    adapter._api_key = "test-gateway-key-long-enough"

    def reply(body):
        messages = body.get("messages") or []
        last_user = max((i for i, row in enumerate(messages) if row.get("role") == "user"), default=-1)
        if last_user < 0 or "Adicione" not in str(messages[last_user].get("content")):
            return start_reply(body)
        if any(row.get("role") == "tool" for row in messages[last_user + 1:]):
            return {"role": "assistant", "content": "A tarefa foi registrada na missão."}
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": "task-once", "type": "function", "function": {
                "name": "tool_call", "arguments": json.dumps({"calls": [{
                    "name": "nara_mission_task_add", "arguments": {
                        "title": "Write report", "body": "Create report.md",
                    },
                }]})},
        }]}

    async def chat_twice():
        app = web.Application()
        app.router.add_post("/api/sessions/{session_id}/chat", adapter._handle_session_chat)
        async with TestClient(TestServer(app)) as client:
            async def send(message):
                response = await client.post(
                    f"/api/sessions/{session_id}/chat", json={"message": message},
                    headers={"Authorization": "Bearer test-gateway-key-long-enough"})
                return response.status, await response.json()

            first = await send("Crie uma missão para escrever um relatório verificável.")
            second = await send("Adicione a tarefa de escrever o relatório.")
            return first, second

    try:
        with _model_server(reply) as (base_url, calls):
            adapter._create_agent = lambda **kwargs: AIAgent(
                provider="custom", base_url=base_url, api_key="fixture", model="fixture-model",
                quiet_mode=True, max_iterations=4, skip_context_files=True, skip_memory=True,
                save_trajectories=False, enabled_toolsets=["mission_control"], session_db=db,
                session_id=kwargs["session_id"], platform="api_server")
            first, second = asyncio.run(chat_twice())
        assert first[0] == second[0] == 200
        assert first[1]["status"] == second[1]["status"] == "completed"
        mission = MissionStore.open_default().list()[0]
        assert mission.status.value == "running"
        assert mission.goal_ref["session_id"] == session_id
        assert len(mission.task_states) == 1
        from nara_cli.kanban_db import get_task
        from nara_cli.kanban_db_connect import connect_closing

        with connect_closing() as conn:
            task = get_task(conn, next(iter(mission.task_states)))
        assert task is not None and task.session_id == session_id
        assert task.assignee == "report-writer"
        routing = next(iter(mission.task_requests.values()))["spec"]["routing"]
        assert routing["basis"] == "profile_role_match"
        assert routing["model"] == {"provider": "ollama", "model": "fixture-writer"}
        assert routing["reason"]
        assert len(calls) >= 4
    finally:
        adapter._response_store.close()
        adapter._run_idempotency_store.close()
        db.close()
