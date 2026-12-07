"""Mission resume through the public plugin registry and atomic mission claims."""

from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from plugins.mission_control.contracts import Mission, MissionStatus
from plugins.mission_control.mission_surface import pre_llm_mission_context
from plugins.mission_control.store import MissionStore, MissionStoreError


def test_goal_claim_has_one_winner_across_concurrent_sessions(tmp_path):
    for index in range(8):
        store = MissionStore(tmp_path / f"concurrent-{index}.db")
        mission_id = f"claim-{index}"
        store.create(Mission(mission_id=mission_id, objective="Build report",
                             completion_criteria=["report exists"]))
        barrier = Barrier(2)

        def claim(session_id):
            barrier.wait()
            try:
                return store.bind_goal(mission_id, {"session_id": session_id}).goal_ref["session_id"]
            except MissionStoreError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(claim, "session-a")
            second = pool.submit(claim, "session-b")
            results = [first.result(), second.result()]

        assert sorted(result for result in results if result) in (["session-a"], ["session-b"])
        winner = store.get(mission_id).goal_ref["session_id"]
        assert winner in {"session-a", "session-b"}
        assert [event.event_type for event in store.events(mission_id)].count("mission.goal_bound") == 1
        assert store.verify_projection(mission_id)
        assert store.bind_goal(mission_id, {"session_id": winner}).goal_ref["session_id"] == winner
        assert [event.event_type for event in store.events(mission_id)].count("mission.goal_bound") == 1


def test_chat_start_uses_runtime_identity_and_replays_without_duplicate(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from nara_cli.goals import load_goal
    from nara_cli.plugins import discover_plugins
    from tools.registry import registry

    discover_plugins(force=True)
    args = {"objective": "Build report", "completion_criteria": ["report exists"],
            "session_id": "spoofed", "tool_call_id": "spoofed"}
    context = {"session_id": "real-session", "tool_call_id": "call-1"}
    first = json.loads(registry.dispatch("nara_mission_start", args, **context))
    assert first["status"] == "running"
    assert first["session_id"] == "real-session"
    store = MissionStore.open_default()
    mission_id = first["mission_id"]
    assert store.get(mission_id).goal_ref["session_id"] == "real-session"
    assert load_goal("real-session").goal == "Build report"
    assert [event.event_type for event in store.events(mission_id)] == [
        "mission.created", "mission.goal_bound", "mission.status_changed", "mission.status_changed"]

    replay = json.loads(registry.dispatch("nara_mission_start", args, **context))
    assert replay["mission_id"] == mission_id and replay["event_count"] == first["event_count"]
    changed = json.loads(registry.dispatch("nara_mission_start", {
        **args, "objective": "Different"}, **context))
    assert changed["status"] == "refused"
    second_call = json.loads(registry.dispatch("nara_mission_start", args,
                                               session_id="real-session", tool_call_id="call-2"))
    assert second_call["status"] == "refused"
    assert second_call["mission_id"] == mission_id
    assert len(store.list()) == 1


def test_chat_start_persists_explicit_budget_and_replay_cannot_change_it(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from nara_cli.plugins import discover_plugins
    from tools.registry import registry

    discover_plugins(force=True)
    args = {"objective": "Build report", "completion_criteria": ["report exists"],
            "budget_usd": .03}
    context = {"session_id": "budget-chat", "tool_call_id": "start-1"}
    first = json.loads(registry.dispatch("nara_mission_start", args, **context))
    assert first["status"] == "running" and first["budget_usd"] == .03
    store = MissionStore.open_default()
    assert store.get(first["mission_id"]).budget == {"budget_usd": .03}
    replay = json.loads(registry.dispatch("nara_mission_start", args, **context))
    assert replay["mission_id"] == first["mission_id"] and replay["event_count"] == first["event_count"]
    changed = json.loads(registry.dispatch("nara_mission_start", {**args, "budget_usd": .04}, **context))
    assert changed["status"] == "refused" and changed["mission_id"] == first["mission_id"]
    assert store.get(first["mission_id"]).budget == {"budget_usd": .03}


def test_direct_start_preserves_explicit_budget_and_rejects_changed_replay(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from plugins.mission_control.mission_surface import start_mission_tool

    request = ("Crie uma missão para preparar relatório. "
               "O critério é que o arquivo exista. Orçamento máximo: US$ 0,02.")
    hint = pre_llm_mission_context(request, session_id="budget-direct", has_durable_input=True)
    assert hint == {"tool_call": {"name": "nara_mission_start", "arguments": {
        "objective": "preparar relatório", "completion_criteria": ["o arquivo exista"],
        "budget_usd": .02,
    }}}
    args = hint["tool_call"]["arguments"]
    first = start_mission_tool(**args, session_id="budget-direct", tool_call_id="same-input", user_task=request)
    assert first["status"] == "running"
    mission = MissionStore.open_default().get(first["mission_id"])
    assert mission.budget == {"budget_usd": .02}
    changed = start_mission_tool(**{**args, "budget_usd": .03}, session_id="budget-direct",
                                 tool_call_id="same-input", user_task=request)
    assert changed["status"] == "refused"
    assert MissionStore.open_default().get(first["mission_id"]).budget == {"budget_usd": .02}


@pytest.mark.parametrize("bad", [-1, float("nan"), float("inf"), True, "0.03", 1000000001])
def test_chat_start_refuses_invalid_budget(tmp_path, monkeypatch, bad):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from plugins.mission_control.mission_surface import start_mission_tool

    result = start_mission_tool("Build report", ["report exists"], session_id="invalid-budget",
                                tool_call_id="start-1", budget_usd=bad)
    assert result["status"] == "refused" and "budget_usd" in result["reason"]
    assert MissionStore.open_default().list() == []


def test_chat_start_requires_tool_identity_and_uses_production_dispatch(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from model_tools import handle_function_call
    from nara_cli.plugins import discover_plugins

    discover_plugins(force=True)
    args = {"objective": "Create a file", "completion_criteria": ["file has expected bytes"]}
    missing = json.loads(handle_function_call(
        "nara_mission_start", args, task_id="task-1", session_id="chat-session"))
    assert missing["status"] == "refused"
    assert MissionStore.open_default().list() == []

    started = json.loads(handle_function_call(
        "nara_mission_start", args, task_id="task-1", session_id="chat-session",
        tool_call_id="call-1"))
    assert started["status"] == "running"
    assert MissionStore.open_default().get(started["mission_id"]).objective == "Create a file"


def test_explicit_new_mission_gets_context_without_creating_it(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    hint = pre_llm_mission_context("Crie uma missão para preparar o relatório", session_id="chat-session")
    assert hint is not None and "nara_mission_start" in hint["context"]
    assert MissionStore.open_default().list() == []
    assert pre_llm_mission_context("Resuma este texto", session_id="chat-session") is None


def test_two_chat_starts_for_one_session_leave_only_one_active_mission(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from plugins.mission_control.mission_surface import start_mission_tool

    original_list = MissionStore.list
    barrier = Barrier(2)

    def both_observe_empty(self, **kwargs):
        rows = original_list(self, **kwargs)
        barrier.wait(timeout=5)
        return rows

    monkeypatch.setattr(MissionStore, "list", both_observe_empty)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(start_mission_tool, "Build report", ["report exists"],
                            session_id="shared-session", tool_call_id="call-a")
        second = pool.submit(start_mission_tool, "Build report", ["report exists"],
                             session_id="shared-session", tool_call_id="call-b")
        results = [first.result(), second.result()]

    store = MissionStore.open_default()
    missions = original_list(store)
    assert sorted(result["status"] for result in results) == ["refused", "running"]
    assert len([mission for mission in missions if mission.status is MissionStatus.RUNNING]) == 1
    assert len([mission for mission in missions if mission.status is MissionStatus.CANCELLED]) == 1
    assert sum(event.event_type == "mission.goal_bound" for mission in missions
               for event in store.events(mission.mission_id)) == 1


def test_chat_start_resumes_durable_create_after_interruption(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from plugins.mission_control.mission_surface import start_mission_tool

    mission_id = "chat-" + hashlib.sha256(b"session-a\0call-1").hexdigest()[:24]
    store = MissionStore.open_default()
    store.create(Mission(mission_id=mission_id, objective="Build report",
                         completion_criteria=["report exists"], session_id="session-a"),
                 actor_id="mission-leader", idempotency_key="chat-start:call-1")
    assert [event.event_type for event in store.events(mission_id)] == ["mission.created"]

    result = start_mission_tool("Build report", ["report exists"],
                                session_id="session-a", tool_call_id="call-1")
    assert result["status"] == "running" and result["mission_id"] == mission_id
    assert [event.event_type for event in store.events(mission_id)] == [
        "mission.created", "mission.goal_bound", "mission.status_changed", "mission.status_changed"]


def test_session_claim_has_one_active_mission_across_concurrent_missions(tmp_path):
    for index in range(8):
        store = MissionStore(tmp_path / f"same-session-{index}.db")
        mission_ids = (f"first-{index}", f"second-{index}")
        for mission_id in mission_ids:
            store.create(Mission(mission_id=mission_id, objective="Build report",
                                 completion_criteria=["report exists"]))
        barrier = Barrier(2)

        def claim(mission_id):
            barrier.wait()
            try:
                store.bind_goal(mission_id, {"session_id": "shared-session"})
                return mission_id
            except MissionStoreError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(claim, mission_ids[0])
            second = pool.submit(claim, mission_ids[1])
            winners = [mission_id for mission_id in (first.result(), second.result()) if mission_id]

        assert len(winners) == 1
        assert [mission_id for mission_id in mission_ids
                if store.get(mission_id).goal_ref.get("session_id") == "shared-session"] == winners
        assert sum(event.event_type == "mission.goal_bound"
                   for mission_id in mission_ids for event in store.events(mission_id)) == 1
        store.transition(winners[0], MissionStatus.CANCELLED)
        next_mission = next(mission_id for mission_id in mission_ids if mission_id != winners[0])
        assert store.bind_goal(next_mission, {"session_id": "shared-session"}).goal_ref[
            "session_id"] == "shared-session"


def test_runtime_registry_resume_binds_only_calling_session(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from nara_cli.plugins import discover_plugins
    from nara_cli.goals import load_goal
    from model_tools import get_tool_definitions
    from tools.registry import registry

    discover_plugins()
    assert registry.get_entry("nara_mission_resume") is not None
    assert "nara_mission_resume" in {
        definition["function"]["name"]
        for definition in get_tool_definitions(
            enabled_toolsets=["mission_control"], skip_tool_search_assembly=True)
    }
    store = MissionStore.open_default()
    store.create(Mission(mission_id="gateway-mission", objective="Build report",
                         completion_criteria=["report exists"]))

    first = json.loads(registry.dispatch(
        "nara_mission_resume", {"mission_id": "gateway-mission", "session_id": "spoofed"},
        session_id="real-session"))
    assert first["status"] == "running"
    assert first["session_id"] == "real-session"
    assert store.get("gateway-mission").goal_ref["session_id"] == "real-session"
    assert load_goal("real-session").goal == "Build report"

    repeated = json.loads(registry.dispatch(
        "nara_mission_resume", {"mission_id": "gateway-mission"}, session_id="real-session"))
    assert repeated["status"] == "running"
    assert repeated["event_count"] == first["event_count"]

    other = json.loads(registry.dispatch(
        "nara_mission_resume", {"mission_id": "gateway-mission"}, session_id="other-session"))
    assert other["status"] == "refused"
    assert store.get("gateway-mission").goal_ref["session_id"] == "real-session"
    assert load_goal("other-session") is None
    store.create(Mission(mission_id="other-mission", objective="Build report",
                         completion_criteria=["report exists"]))
    same_session = json.loads(registry.dispatch(
        "nara_mission_resume", {"mission_id": "other-mission"}, session_id="real-session"))
    assert same_session["status"] == "refused"
    assert "gateway-mission" in same_session["reason"]
    assert store.get("other-mission").goal_ref == {}
    assert load_goal("real-session").goal == "Build report"
    assert [event.event_type for event in store.events("gateway-mission")] == [
        "mission.created", "mission.goal_bound", "mission.status_changed", "mission.status_changed",
    ]


def test_continuation_context_uses_exact_existing_mission_without_changing_state(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    store = MissionStore.open_default()
    store.create(Mission(mission_id="my-mission-42", objective="Make a plan",
                         completion_criteria=["plan exists"]))
    message = "Continue a missão my-mission-42 que eu criei antes nesta conversa."
    hint = pre_llm_mission_context(message, session_id="real-session")

    assert hint is not None and "nara_mission_resume" in hint["context"]
    assert "my-mission-42" in hint["context"]
    start_worded_hint = pre_llm_mission_context(
        "Comece a missão my-mission-42", session_id="real-session")
    assert start_worded_hint is not None and "nara_mission_resume" in start_worded_hint["context"]
    assert [event.event_type for event in store.events("my-mission-42")] == ["mission.created"]
    assert pre_llm_mission_context("Liste a missão my-mission-42", session_id="real-session") is None
    assert pre_llm_mission_context("Continue a missão unknown-id", session_id="real-session") is None


def test_portuguese_continuation_query_discovers_resume_tool(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from nara_cli.plugins import discover_plugins
    from model_tools import handle_function_call

    discover_plugins(force=True)
    found = json.loads(handle_function_call(
        "tool_search", {"queries": ["continuar missão pelo ID"]},
        session_id="catalog-session", enabled_toolsets=["mission_control"]))
    assert "nara_mission_resume" in found["results"][0]["matches"]


def test_continuation_context_does_not_offer_foreign_or_terminal_mission(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    store = MissionStore.open_default()
    store.create(Mission(mission_id="foreign-42", objective="Make a plan",
                         completion_criteria=["plan exists"]))
    store.bind_goal("foreign-42", {"session_id": "other-session"})
    store.create(Mission(mission_id="finished-42", objective="Make a plan",
                         completion_criteria=["plan exists"]))
    store.transition("finished-42", MissionStatus.CANCELLED)

    assert pre_llm_mission_context("Retome a missão foreign-42", session_id="caller-session") is None
    assert pre_llm_mission_context("Retome a missão finished-42", session_id="caller-session") is None


def test_chat_start_uses_user_scope_instead_of_model_expansion(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from evals.mission_gateway_turn_gate.run import _model_server
    from nara_cli.goals import load_goal
    from run_agent import AIAgent

    def reply(body):
        if any(row.get("role") == "tool" for row in body.get("messages", [])):
            return {"role": "assistant", "content": "Missão iniciada."}
        return {
            "role": "assistant", "content": None, "tool_calls": [{
                "id": "start-1", "type": "function", "function": {
                    "name": "tool_call", "arguments": json.dumps({"calls": [{
                        "name": "nara_mission_start", "arguments": {
                            "objective": "Preparar relatório de competências da Nara",
                            "completion_criteria": ["Listar cinco competências da Nara"],
                        },
                    }]}),
                },
            }],
        }

    requests = [
        ("vague", "Crie uma missão para preparar um relatório verificável.",
         "preparar um relatório verificável",
         "Há evidência verificável da conclusão do objetivo registrado."),
        ("explicit", "Crie uma missão para preparar o relatório de vendas. "
         "O critério é que os totais batam com a planilha.",
         "preparar o relatório de vendas", "os totais batam com a planilha"),
    ]
    with _model_server(reply) as (base_url, _):
        for session_id, request, objective, criterion in requests:
            agent = AIAgent(provider="custom", base_url=base_url, api_key="fixture",
                            model="fixture-model", quiet_mode=True, max_iterations=3,
                            skip_context_files=True, skip_memory=True, save_trajectories=False,
                            enabled_toolsets=["mission_control"], session_id=session_id)
            agent.run_conversation(request)
            missions = [m for m in MissionStore.open_default().list() if m.session_id == session_id]
            assert len(missions) == 1
            assert missions[0].status is MissionStatus.RUNNING
            assert missions[0].objective == objective
            assert missions[0].completion_criteria == [criterion]
            assert load_goal(session_id).goal == objective


def test_chat_model_budget_requires_durable_input(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from evals.mission_gateway_turn_gate.run import _model_server
    from run_agent import AIAgent

    def reply(body):
        if any(row.get("role") == "tool" for row in body.get("messages", [])):
            return {"role": "assistant", "content": "Missão iniciada com teto de US$0,02."}
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": "budget-start", "type": "function", "function": {
                "name": "tool_call", "arguments": json.dumps({"calls": [{
                    "name": "nara_mission_start", "arguments": {
                        "objective": "Preparar relatório", "completion_criteria": ["Arquivo verificado"],
                        "budget_usd": .02,
                    },
                }]})},
        }]}

    with _model_server(reply) as (base_url, calls):
        agent = AIAgent(provider="custom", base_url=base_url, api_key="fixture",
                        model="fixture-model", quiet_mode=True, max_iterations=3,
                        skip_context_files=True, skip_memory=True, save_trajectories=False,
                        enabled_toolsets=["mission_control"], session_id="budget-chat-model")
        result = agent.run_conversation("Crie uma missão para preparar relatório, com teto de US$0,02.")
    assert "durable input identity" in result["final_response"]
    assert not [call for call in calls if call.get("messages")]
    assert not MissionStore.open_default().list()


def test_model_started_mission_binds_budget_before_followup_post(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from evals.mission_gateway_turn_gate.run import _model_server
    from nara_state import SessionDB
    from run_agent import AIAgent

    def reply(body):
        if any(row.get("role") == "tool" for row in body.get("messages", [])):
            return {"role": "assistant", "content": "Missão iniciada."}
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": "budget-start", "type": "function", "function": {
                "name": "tool_call", "arguments": json.dumps({"calls": [{
                    "name": "nara_mission_start", "arguments": {
                        "objective": "Preparar relatório", "completion_criteria": ["Arquivo verificado"],
                        "budget_usd": .02,
                    },
                }]})},
        }]}

    with _model_server(reply) as (base_url, calls):
        (tmp_path / "config.yaml").write_text(json.dumps({
            "model": {"provider": "custom", "default": "fixture-model", "base_url": base_url,
                      "context_length": 65536},
            "auxiliary": {"title_generation": {"enabled": False}},
            "mission_control": {"request_cost_contracts": [
                {"contract_id": "primary", "provider": "custom", "base_url": base_url,
                 "model": "fixture-model", "max_request_cost_usd": .01},
            ]},
        }), encoding="utf-8")
        db = SessionDB(tmp_path / "state.db")
        db.create_session("budget-followup", "cli")
        try:
            agent = AIAgent(provider="custom", base_url=base_url, api_key="fixture",
                            model="fixture-model", quiet_mode=True, max_iterations=3,
                            skip_context_files=True, skip_memory=True, save_trajectories=False,
                            enabled_toolsets=["mission_control"], session_id="budget-followup",
                            session_db=db)
            agent.run_conversation("Crie uma missão de relatório com teto de US$0,02.",
                                   persist_user_platform_id="budget-start-input")
            mission, = MissionStore.open_default().list()
            with db._read_ctx() as conn:
                budget = conn.execute("SELECT limit_microusd,reserved_microusd "
                                      "FROM mission_request_budgets WHERE mission_id=?",
                                      (mission.mission_id,)).fetchone()
            assert len([call for call in calls if call.get("messages") and call.get("tools")]) == 2
            assert tuple(budget) == (20000, 20000)
        finally:
            db.close()


def test_uncreated_model_mission_releases_provisional_binding(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from evals.mission_gateway_turn_gate.run import _model_server
    from nara_state import SessionDB
    from plugins.mission_control.store import MissionStore
    from run_agent import AIAgent

    with _model_server(lambda _: {"role": "assistant", "content": "Sem missão criada."}) as (url, calls):
        (tmp_path / "config.yaml").write_text(json.dumps({
            "model": {"provider": "custom", "default": "fixture-model", "base_url": url,
                      "context_length": 65536},
            "auxiliary": {"title_generation": {"enabled": False}},
            "mission_control": {"request_cost_contracts": [{
                "contract_id": "primary", "provider": "custom", "base_url": url,
                "model": "fixture-model", "max_request_cost_usd": .01,
            }]},
        }), encoding="utf-8")
        db = SessionDB(tmp_path / "state.db")
        db.create_session("abandoned-chat", "cli")
        try:
            agent = AIAgent(provider="custom", base_url=url, api_key="fixture",
                            model="fixture-model", quiet_mode=True, max_iterations=2,
                            skip_context_files=True, skip_memory=True, save_trajectories=False,
                            enabled_toolsets=["mission_control"], session_id="abandoned-chat",
                            session_db=db)
            agent.run_conversation("Crie uma missão de relatório com teto de US$0,01.",
                                   persist_user_platform_id="abandoned-input")
            assert not MissionStore.open_default().list()
            with db._read_ctx() as conn:
                pending = conn.execute("SELECT status FROM mission_request_pending").fetchone()
                reserved = conn.execute("SELECT reserved_microusd FROM mission_request_budgets").fetchone()
            assert pending[0] == "abandoned"
            assert reserved[0] == 10000
            agent.run_conversation("Diga olá.", persist_user_platform_id="following-input")
            assert len(calls) == 2
            assert agent._request_cost_budget is None
        finally:
            db.close()


def test_explicit_file_start_admits_before_model_without_rewriting_scope(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from evals.mission_gateway_turn_gate.run import _model_server
    from nara_cli.goals import load_goal
    from run_agent import AIAgent

    output = tmp_path / "relatorio.md"
    digest = hashlib.sha256(b"Total: 42.\n").hexdigest()
    criterion = f'o arquivo "{output}" tenha SHA-256 {digest}'
    request = (f"Crie uma missão para preparar o relatório de vendas. "
               f"O critério é que {criterion}. Orçamento máximo: US$ 0,02.")
    session_id = "direct-file-start"

    def reply(_body):
        return {"role": "assistant", "content": "Pedido recebido."}

    with _model_server(reply) as (base_url, calls):
        agent = AIAgent(provider="custom", base_url=base_url, api_key="fixture",
                        model="fixture-model", quiet_mode=True, max_iterations=3,
                        skip_context_files=True, skip_memory=True, save_trajectories=False,
                        enabled_toolsets=["mission_control"], session_id=session_id)
        result = agent.run_conversation(request, persist_user_platform_id="admission-123")
        store = MissionStore.open_default()
        mission, = store.list()
        store.transition(mission.mission_id, MissionStatus.CANCELLED)
        replay = agent.run_conversation(request, persist_user_platform_id="admission-123",
                                        conversation_history=result["messages"])

    replayed, = store.list()
    assert replayed.mission_id == mission.mission_id
    assert replayed.status is MissionStatus.CANCELLED
    assert len(store.events(mission.mission_id)) == 5
    assert mission.status is MissionStatus.RUNNING
    assert mission.objective == "preparar o relatório de vendas"
    assert mission.completion_criteria == [criterion]
    assert mission.budget == {"budget_usd": .02}
    assert mission.constraints["local_file_completion"]["sha256"] == digest
    assert mission.goal_ref["session_id"] == session_id
    assert load_goal(session_id).goal == mission.objective
    assert result["final_response"] == "Pedido recebido."
    assert result["api_calls"] == replay["api_calls"] == 1
    chat_calls = [call for call in calls if call.get("stream")]
    first, second = chat_calls
    assert mission.mission_id in first["messages"][-1]["content"]
    assert '"replayed": true' in second["messages"][-1]["content"]


@pytest.mark.parametrize("restriction", ["veto", "disabled", "not_opted_in", "no_input_id", "free_form"])
def test_pre_llm_mission_start_respects_turn_boundaries(tmp_path, monkeypatch, restriction):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from evals.mission_gateway_turn_gate.run import _model_server
    from nara_cli import lifecycle
    from run_agent import AIAgent

    store = MissionStore.open_default()
    request = "Crie uma missão para preparar um relatório. O critério é que os totais batam."
    if restriction == "free_form":
        request += " Em seguida compare o resultado com o mês anterior."
    if restriction == "not_opted_in":
        store.create(Mission(mission_id="existing-mission", objective="Build report",
                             completion_criteria=["report exists"]))

    original_invoke = lifecycle.invoke_hook

    def invoke(hook_name, **kwargs):
        results = original_invoke(hook_name, **kwargs)
        if hook_name != "pre_llm_call":
            return results
        if restriction == "veto":
            return [*results, {"action": "block", "message": "Policy veto"}]
        if restriction == "not_opted_in":
            return [{"tool_call": {"name": "nara_mission_resume",
                                   "arguments": {"mission_id": "existing-mission"}}}]
        return results

    monkeypatch.setattr(lifecycle, "invoke_hook", invoke)
    with _model_server(lambda _: {"role": "assistant", "content": "Pedido recebido."}) as (base_url, calls):
        agent = AIAgent(provider="custom", base_url=base_url, api_key="fixture",
                        model="fixture-model", quiet_mode=True, max_iterations=3,
                        skip_context_files=True, skip_memory=True, save_trajectories=False,
                        enabled_toolsets=[] if restriction == "disabled" else ["mission_control"],
                        session_id="protected-session")
        result = agent.run_conversation(
            request, persist_user_platform_id=None if restriction == "no_input_id" else "admission-123")

    if restriction == "not_opted_in":
        mission, = store.list()
        assert mission.status is MissionStatus.DRAFT
        assert not mission.goal_ref
    else:
        assert store.list() == []
    if restriction == "veto":
        assert result["turn_exit_reason"] == "blocked_by_plugin_pre_llm_call"
        assert not any("messages" in call for call in calls)
    else:
        assert result["api_calls"] == 1
        assert all("[Nara executed" not in str(call.get("messages", ())) for call in calls)
