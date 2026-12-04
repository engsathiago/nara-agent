"""An exact report request reaches canonical Kanban on the first gateway model call."""

from __future__ import annotations

import asyncio
import json

import pytest

from evals.mission_gateway_turn_gate.run import _model_server
from evals.mission_worker_gate.run import _owner
from plugins.mission_control.store import MissionStore
from tests.waiting import async_wait_until


async def _submit(client, session_id, input_id, text):
    submitted = await client.rpc(
        "prompt.submit", session_id=session_id, input_id=input_id, text=text)

    async def terminal():
        receipt = await client.rpc(
            "prompt.receipt", session_id=session_id, admission_id=submitted["admission_id"])
        assert receipt["status"] != "unknown", receipt
        return receipt["status"] == "terminal"

    await async_wait_until(terminal, timeout=30, interval=0.1, what="gateway turn to settle")
    return submitted


@pytest.mark.live_system_guard_bypass
@pytest.mark.platforms("posix")
def test_gateway_admits_exact_report_task_before_model(tmp_path, monkeypatch):
    from nara_cli.config_defaults import DEFAULT_CONFIG
    from nara_cli.gateway_client import connect_gateway
    from nara_cli.kanban_db import get_task
    from nara_cli.kanban_db_connect import connect_closing

    home = tmp_path / "state"
    home.mkdir()
    specialist = home / "profiles" / "relatorios"
    specialist.mkdir(parents=True)
    (specialist / "profile.yaml").write_text("description: gravar relatório\n", encoding="utf-8")
    monkeypatch.setenv("NARA_HOME", str(home))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(home))
    output = tmp_path / "report.md"
    start = "Crie uma missão para preparar as vendas. O critério é que o relatório exista."
    task_body = f'gravar o relatório em "{output}". O conteúdo deve ser exatamente "Total: 42.".'
    add = f"Adicione uma tarefa à missão para {task_body}"
    followup = add + " Em seguida, faça uma revisão."
    store = MissionStore.open_default()
    observed = []

    def reply(body):
        if not body.get("stream"):
            return {"role": "assistant", "content": '{"verdict": "continue", "reason": "fixture"}'}
        prompt = str(body["messages"][-1]["content"])
        if add in prompt:
            mission, = store.list()
            observed.append((prompt, len(mission.task_states)))
        return {"role": "assistant", "content": "Recebido."}

    async def chat(endpoint):
        async with connect_gateway(endpoint) as client:
            session = await client.rpc("session.create", request_id="report-chat", source="cli")
            sid = session["session_id"]
            await _submit(client, sid, "start", start)
            await _submit(client, sid, "expanded", followup)
            first = await _submit(client, sid, "add", add)
            replay = await _submit(client, sid, "add", add)
            assert replay["admission_id"] == first["admission_id"]
            return sid

    with _model_server(reply) as (url, _):
        config = {
            "_config_version": DEFAULT_CONFIG["_config_version"],
            "gateway": {"standalone": True},
            "kanban": {"dispatch_in_gateway": False},
            "model": {"provider": "custom", "default": "fixture", "base_url": url, "context_length": 65536},
            "platform_toolsets": {"cli": ["mission_control"]},
            "auxiliary": {"title_generation": {"enabled": False}},
            "agent": {"api_max_retries": 1},
        }
        (home / "config.yaml").write_text(json.dumps(config), encoding="utf-8")
        (home / "models_dev_cache.json").write_text('{"offline": {"id": "offline", "models": {}}}',
                                                     encoding="utf-8")
        (home / ".env").write_text("OPENAI_API_KEY=loopback-only\n", encoding="utf-8")
        with _owner(home, tmp_path) as (_, endpoint):
            session_id = asyncio.run(chat(endpoint))

    expanded, direct = observed
    assert expanded[1] == 0
    assert direct[1] == 1
    assert '"status": "linked"' in direct[0]
    mission, = store.list()
    assert mission.goal_ref["session_id"] == session_id
    request, = mission.task_requests.values()
    assert request["spec"]["routing"]["requested_assignee"] is None
    assert request["spec"]["routing"]["basis"] == "profile_role_match"
    assert request["spec"]["body"] == task_body
    with connect_closing() as conn:
        canonical = get_task(conn, request["task_id"])
        assert canonical.body == task_body
        assert canonical.assignee == request["spec"]["assignee"] == "relatorios"
    assert not output.exists()


def test_direct_task_retry_preserves_scope_and_cannot_move_to_another_mission(tmp_path, monkeypatch):
    from model_tools import handle_function_call
    from nara_cli.plugins import discover_plugins
    from plugins.mission_control.contracts import Mission, MissionStatus
    from plugins.mission_control.mission_surface import start_mission_tool

    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    discover_plugins(force=True)
    session_id = "reports-chat"
    first = start_mission_tool("Sales", ["Report exists"], session_id=session_id, tool_call_id="start-1")
    body = 'gravar o relatório em "/reports/sales.md". O conteúdo deve ser exatamente "Total: 42.".'
    args = {"title": 'gravar o relatório em "/reports/sales.md"', "body": body}

    def add(arguments):
        return json.loads(handle_function_call(
            "nara_mission_task_add", arguments, session_id=session_id,
            tool_call_id="pre-llm:test-stable-input", user_task=f"Adicione uma tarefa à missão para {body}"))

    assert add({**args, "body": "Alterado."})["status"] == "refused"
    linked = add(args)
    assert linked["status"] == "linked"
    assert add(args) == linked
    store = MissionStore.open_default()
    store.transition(first["mission_id"], MissionStatus.CANCELLED)
    second = store.create(Mission(
        mission_id="stock", objective="Stock", completion_criteria=["Report exists"]))
    store.bind_goal(second.mission_id, {"session_id": session_id})
    store.transition(second.mission_id, MissionStatus.PLANNED)
    store.transition(second.mission_id, MissionStatus.RUNNING)
    assert add(args)["status"] == "refused"
    assert store.get(second.mission_id).task_requests == {}
