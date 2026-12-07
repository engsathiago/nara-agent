"""A bound chat leader reserves against the same owner mission counter as Kanban workers."""

import asyncio
import json

import pytest

from agent.request_cost_budget import _contracts
from nara_state_runtime import RuntimeStoreError
from plugins.mission_control.mission_surface import start_mission_tool
from tests.gateway.test_session_resume_config_refresh import _call, _connect, _owner_authority
from tests.waiting import async_wait_until


@pytest.mark.asyncio
async def test_owner_reserves_bound_leader_before_model_and_refuses_foreign_session(tmp_path, monkeypatch):
    from gateway import run
    from nara_state_mission_request_costs import _open, _reserve, _summary

    home = tmp_path / "profile"
    home.mkdir()
    config = (
        'model: {default: fixture-model, provider: custom, base_url: "http://127.0.0.1:9/v1"}\n'
        'mission_control:\n  request_cost_contracts:\n'
        '    - contract_id: primary\n      provider: custom\n'
        '      base_url: "http://127.0.0.1:9/v1"\n'
        '      model: fixture-model\n      max_request_cost_usd: 0.01\n'
    )
    (home / "config.yaml").write_text(config, encoding="utf-8")
    monkeypatch.setenv("NARA_HOME", str(home))
    monkeypatch.setattr(run, "_nara_home", home)
    store, authority = await _owner_authority(home)
    connection = _connect(authority)
    try:
        session_id = (await _call(connection, "session.create", request_id="leader", source="cli",
                                  cwd=str(tmp_path)))["session_id"]
        foreign_id = (await _call(connection, "session.create", request_id="foreign", source="cli",
                                  cwd=str(tmp_path)))["session_id"]
        started = start_mission_tool("Write report", ["Report verified"], session_id=session_id,
                                     tool_call_id="direct-start", budget_usd=.02)
        assert started["status"] == "running"
        mission_id = started["mission_id"]
        contracts = _contracts([{
            "contract_id": "primary", "provider": "custom", "base_url": "http://127.0.0.1:9/v1",
            "model": "fixture-model", "max_request_cost_usd": .01,
        }])
        open_payload = {"mission_id": mission_id, "limit_microusd": 20000, "contracts": contracts}
        with pytest.raises(RuntimeStoreError, match="budget_unavailable"):
            store._db._execute_write(lambda conn: _open(store._db, conn, foreign_id, open_payload))
        store._db._execute_write(lambda conn: _open(store._db, conn, session_id, open_payload))
        request = {"mission_id": mission_id, "contract_id": "primary", "ceiling_microusd": 10000}
        first = store._db._execute_write(lambda conn: _reserve(store._db, conn, session_id, request))
        second = store._db._execute_write(lambda conn: _reserve(store._db, conn, session_id, request))
        assert first["request_id"] != second["request_id"]
        with pytest.raises(RuntimeStoreError, match="request_budget_exhausted"):
            store._db._execute_write(lambda conn: _reserve(store._db, conn, session_id, request))
        summary = store._db._execute_write(lambda conn: _summary(store._db, conn, session_id,
                                                                  {"mission_id": mission_id}))
        assert summary["mission_reserved_microusd"] == summary["reserved_microusd"] == 20000
        assert len(summary["reservations"]) == 2
        with store._db._read_ctx() as conn:
            rows = conn.execute("SELECT contract_id FROM mission_request_reservations WHERE mission_id=?",
                                (mission_id,)).fetchall()
        assert len(rows) == 2 and {row[0] for row in rows} == {"primary"}

        from agent.request_cost_budget import existing_leader_budget
        from nara_cli.goals import GoalManager
        from plugins.mission_control.contracts import MissionStatus
        from plugins.mission_control.store import MissionStore

        MissionStore.open_default().transition(mission_id, MissionStatus.CANCELLED)
        GoalManager(session_id=session_id).mark_done("First mission ended")
        next_mission = start_mission_tool("Write another report", ["Second verified"],
                                          session_id=session_id, tool_call_id="second-start",
                                          budget_usd=.02)
        assert next_mission["status"] == "running", next_mission
        next_id = next_mission["mission_id"]
        store._db._execute_write(lambda conn: _open(store._db, conn, session_id,
                                                     {**open_payload, "mission_id": next_id}))
        store._db._execute_write(lambda conn: _reserve(store._db, conn, session_id,
                                                        {**request, "mission_id": next_id}))
        assert existing_leader_budget(store._db, session_id).session_id == next_id
        old = store._db._execute_write(lambda conn: _summary(store._db, conn, session_id,
                                                              {"mission_id": mission_id}))
        new = store._db._execute_write(lambda conn: _summary(store._db, conn, session_id,
                                                              {"mission_id": next_id}))
        assert (old["reserved_microusd"], len(old["reservations"])) == (20000, 2)
        assert (new["reserved_microusd"], len(new["reservations"])) == (10000, 1)
    finally:
        await connection.close()
        store.close_all_db_handles()


@pytest.mark.live_system_guard_bypass
@pytest.mark.platforms("posix")
@pytest.mark.parametrize("cap,expected_calls", [("0,01", 1), ("0,02", 2)])
def test_gateway_direct_mission_reserves_leader_before_first_post(
    tmp_path, monkeypatch, cap, expected_calls,
):
    from evals.mission_gateway_turn_gate.run import _model_server
    from evals.mission_worker_gate.run import _owner
    from nara_cli.config_defaults import DEFAULT_CONFIG
    from nara_cli.gateway_client import connect_gateway
    from nara_state import SessionDB
    from plugins.mission_control.store import MissionStore

    home = tmp_path / "profile"
    home.mkdir()
    monkeypatch.setenv("NARA_HOME", str(home))
    request = ("Crie uma missão para preparar relatório. O critério é que arquivo verificado. "
               f"Orçamento máximo: US$ {cap}.")

    def reply(_body):
        return {"role": "assistant", "content": "Missão registrada."}

    async def chat(endpoint):
        async with connect_gateway(endpoint) as client:
            session = await client.rpc("session.create", request_id="leader", source="cli")
            sid = session["session_id"]

            async def submit(input_id, text):
                admitted = await client.rpc("prompt.submit", session_id=sid, input_id=input_id,
                                            text=text)

                async def settled():
                    receipt = await client.rpc("prompt.receipt", session_id=sid,
                                               admission_id=admitted["admission_id"])
                    assert receipt["status"] != "unknown", receipt
                    return receipt["status"] == "terminal"

                await async_wait_until(settled, timeout=30, interval=.1, what="leader turn")

            await submit("first", request)
            await submit("second", "Continue a missão e informe o estado.")
            return sid

    with _model_server(reply) as (url, calls):
        config = {
            "_config_version": DEFAULT_CONFIG["_config_version"],
            "gateway": {"standalone": True},
            "model": {"provider": "custom", "default": "fixture-model", "base_url": url,
                      "context_length": 65536},
            "platform_toolsets": {"cli": ["mission_control"]},
            "auxiliary": {"title_generation": {"enabled": False}},
            "agent": {"api_max_retries": 1},
            "mission_control": {"request_cost_contracts": [{
                "contract_id": "primary", "provider": "custom", "base_url": url,
                "model": "fixture-model", "max_request_cost_usd": .01,
            }]},
        }
        (home / "config.yaml").write_text(json.dumps(config), encoding="utf-8")
        (home / "models_dev_cache.json").write_text('{"offline": {"id": "offline", "models": {}}}',
                                                      encoding="utf-8")
        (home / ".env").write_text("OPENAI_API_KEY=loopback-only\n", encoding="utf-8")
        with _owner(home, tmp_path) as (_, endpoint):
            sid = asyncio.run(chat(endpoint))

    mission, = MissionStore.open_default().list()
    assert mission.goal_ref["session_id"] == sid
    db = SessionDB(home / "state.db")
    try:
        with db._read_ctx() as conn:
            budget = conn.execute("SELECT limit_microusd,reserved_microusd FROM mission_request_budgets "
                                  "WHERE mission_id=?", (mission.mission_id,)).fetchone()
            reservations = conn.execute("SELECT ceiling_microusd FROM mission_request_reservations "
                                        "WHERE mission_id=?", (mission.mission_id,)).fetchall()
        assert len(calls) == expected_calls
        assert tuple(budget) == (int(float(cap.replace(",", ".")) * 1000000), expected_calls * 10000)
        assert [row[0] for row in reservations] == [10000] * expected_calls
    finally:
        db.close()


@pytest.mark.live_system_guard_bypass
@pytest.mark.platforms("posix")
@pytest.mark.parametrize("cap,expected_calls", [("0,01", 1), ("0,02", 2)])
def test_gateway_model_started_mission_reserves_first_post(
    tmp_path, monkeypatch, cap, expected_calls,
):
    from evals.mission_gateway_turn_gate.run import _model_server
    from evals.mission_worker_gate.run import _owner
    from nara_cli.config_defaults import DEFAULT_CONFIG
    from nara_cli.gateway_client import connect_gateway
    from nara_state import SessionDB
    from plugins.mission_control.store import MissionStore

    home = tmp_path / "profile"
    home.mkdir()
    monkeypatch.setenv("NARA_HOME", str(home))

    def reply(body):
        if any(row.get("role") == "tool" for row in body.get("messages", [])):
            return {"role": "assistant", "content": "Missão iniciada."}
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": "start", "type": "function", "function": {
                "name": "tool_call", "arguments": json.dumps({"calls": [{
                    "name": "nara_mission_start", "arguments": {
                        "objective": "Preparar relatório", "completion_criteria": ["Arquivo verificado"],
                        "budget_usd": float(cap.replace(",", ".")),
                    },
                }]})},
        }]}

    async def chat(endpoint):
        async with connect_gateway(endpoint) as client:
            session = await client.rpc("session.create", request_id="leader", source="cli")
            sid = session["session_id"]
            admitted = await client.rpc("prompt.submit", session_id=sid,
                                        input_id="model-start", text=f"Crie uma missão de relatório com teto de US${cap}.")

            async def settled():
                receipt = await client.rpc("prompt.receipt", session_id=sid,
                                           admission_id=admitted["admission_id"])
                assert receipt["status"] != "unknown", receipt
                return receipt["status"] == "terminal"

            await async_wait_until(settled, timeout=30, interval=.1, what="model-started leader turn")
            return sid

    with _model_server(reply) as (url, calls):
        config = {
            "_config_version": DEFAULT_CONFIG["_config_version"],
            "gateway": {"standalone": True},
            "model": {"provider": "custom", "default": "fixture-model", "base_url": url,
                      "context_length": 65536},
            "platform_toolsets": {"cli": ["mission_control"]},
            "auxiliary": {"title_generation": {"enabled": False}},
            "agent": {"api_max_retries": 1},
            "mission_control": {"request_cost_contracts": [{
                "contract_id": "primary", "provider": "custom", "base_url": url,
                "model": "fixture-model", "max_request_cost_usd": .01,
            }]},
        }
        (home / "config.yaml").write_text(json.dumps(config), encoding="utf-8")
        (home / "models_dev_cache.json").write_text('{"offline": {"id": "offline", "models": {}}}',
                                                      encoding="utf-8")
        (home / ".env").write_text("OPENAI_API_KEY=loopback-only\n", encoding="utf-8")
        with _owner(home, tmp_path) as (_, endpoint):
            sid = asyncio.run(chat(endpoint))

    mission, = MissionStore.open_default().list()
    assert mission.goal_ref["session_id"] == sid
    db = SessionDB(home / "state.db")
    try:
        with db._read_ctx() as conn:
            budget = conn.execute("SELECT limit_microusd,reserved_microusd FROM mission_request_budgets "
                                  "WHERE mission_id=?", (mission.mission_id,)).fetchone()
            pending = conn.execute("SELECT status FROM mission_request_pending "
                                   "WHERE mission_id=?", (mission.mission_id,)).fetchone()
        assert len(calls) == expected_calls
        assert tuple(budget) == (int(float(cap.replace(",", ".")) * 1000000), expected_calls * 10000)
        assert pending[0] == "promoted"
    finally:
        db.close()


@pytest.mark.live_system_guard_bypass
@pytest.mark.platforms("posix")
def test_gateway_reuses_one_chat_for_two_budgeted_missions(tmp_path, monkeypatch):
    from evals.mission_gateway_turn_gate.run import _model_server
    from evals.mission_worker_gate.run import _owner
    from nara_cli.config_defaults import DEFAULT_CONFIG
    from nara_cli.gateway_client import connect_gateway
    from nara_cli.goals import GoalManager
    from nara_state import SessionDB
    from plugins.mission_control.contracts import MissionStatus
    from plugins.mission_control.store import MissionStore

    home = tmp_path / "profile"
    home.mkdir()
    monkeypatch.setenv("NARA_HOME", str(home))

    async def chat(endpoint):
        async with connect_gateway(endpoint) as client:
            session = await client.rpc("session.create", request_id="serial", source="cli")
            sid = session["session_id"]
            for index in (1, 2):
                text = (f"Crie uma missão para relatório {index}. "
                        f"O critério é que arquivo {index} exista. Orçamento máximo: US$ 0,01.")
                admitted = await client.rpc("prompt.submit", session_id=sid,
                                            input_id=f"mission-{index}", text=text)

                async def settled():
                    receipt = await client.rpc("prompt.receipt", session_id=sid,
                                               admission_id=admitted["admission_id"])
                    return receipt["status"] == "terminal"

                await async_wait_until(settled, timeout=30, interval=.1, what="sequential leader turn")
                if index == 1:
                    first, = MissionStore.open_default().list()
                    MissionStore.open_default().transition(first.mission_id, MissionStatus.CANCELLED)
                    GoalManager(session_id=sid).mark_done("First mission ended")
            return sid

    with _model_server(lambda _: {"role": "assistant", "content": "Missão registrada."}) as (url, calls):
        config = {
            "_config_version": DEFAULT_CONFIG["_config_version"],
            "gateway": {"standalone": True},
            "model": {"provider": "custom", "default": "fixture-model", "base_url": url,
                      "context_length": 65536},
            "platform_toolsets": {"cli": ["mission_control"]},
            "auxiliary": {"title_generation": {"enabled": False}},
            "agent": {"api_max_retries": 1},
            "mission_control": {"request_cost_contracts": [{
                "contract_id": "primary", "provider": "custom", "base_url": url,
                "model": "fixture-model", "max_request_cost_usd": .01,
            }]},
        }
        (home / "config.yaml").write_text(json.dumps(config), encoding="utf-8")
        (home / "models_dev_cache.json").write_text('{"offline": {"id": "offline", "models": {}}}',
                                                      encoding="utf-8")
        (home / ".env").write_text("OPENAI_API_KEY=loopback-only\n", encoding="utf-8")
        with _owner(home, tmp_path) as (_, endpoint):
            sid = asyncio.run(chat(endpoint))

    missions = sorted(MissionStore.open_default().list(), key=lambda mission: mission.objective)
    assert len(calls) == 2 and len(missions) == 2
    assert all(mission.goal_ref["session_id"] == sid for mission in missions)
    db = SessionDB(home / "state.db")
    try:
        with db._read_ctx() as conn:
            rows = conn.execute("SELECT mission_id,reserved_microusd FROM mission_request_budgets "
                                "ORDER BY mission_id").fetchall()
        assert [(row[0], row[1]) for row in rows] == [
            (mission.mission_id, 10000) for mission in sorted(missions, key=lambda item: item.mission_id)]
    finally:
        db.close()
