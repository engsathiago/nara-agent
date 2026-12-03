"""A chat mission can request a real Kanban task without duplicate effects."""

from __future__ import annotations

import json
import asyncio

import pytest

from plugins.mission_control.store import MissionStore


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


def test_chat_task_refuses_nonexistent_profile_before_persisting_intent(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from model_tools import handle_function_call
    from nara_cli.plugins import discover_plugins

    discover_plugins(force=True)
    started = json.loads(handle_function_call(
        "nara_mission_start", {"objective": "Build report",
                               "completion_criteria": ["report exists"]},
        task_id="turn-1", session_id="session-a", tool_call_id="start-1"))
    result = json.loads(handle_function_call(
        "nara_mission_task_add", {"title": "Write report", "assignee": "missing-worker-20261203",
                                  "body": "Create report.md"},
        task_id="turn-2", session_id="session-a", tool_call_id="task-1"))
    assert result["status"] == "refused"
    assert "assignee" in result["reason"]
    assert MissionStore.open_default().get(started["mission_id"]).task_requests == {}


def test_gateway_chat_starts_mission_then_links_real_task(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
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
        if "Adicione" not in str(messages[last_user].get("content")):
            return start_reply(body)
        if any(row.get("role") == "tool" for row in messages[last_user + 1:]):
            return {"role": "assistant", "content": "A tarefa foi registrada na missão."}
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": "task-once", "type": "function", "function": {
                "name": "tool_call", "arguments": json.dumps({"calls": [{
                    "name": "nara_mission_task_add", "arguments": {
                        "title": "Write report", "assignee": "default", "body": "Create report.md",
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
            second = await send("Adicione a tarefa de escrever o relatório para o perfil default.")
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
        assert len(calls) >= 4
    finally:
        adapter._response_store.close()
        adapter._run_idempotency_store.close()
        db.close()
