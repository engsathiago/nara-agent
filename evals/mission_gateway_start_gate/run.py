"""Exercise a new mission from one real gateway chat turn through Nara's tool loop."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import nullcontext
import json
import os
from pathlib import Path
from typing import Any

from evals.mission_gateway_turn_gate.run import _model_server
from evals.mission_surface_gate.run import _cli, _dashboard, _env, _get


SESSION_ID = "gateway-start-session"
OBJECTIVE = "Write one verified report"
CRITERIA = ["The report exists and its contents pass independent verification"]


def _reply(body: dict[str, Any]) -> dict[str, Any]:
    messages = body.get("messages") or []
    last_user = max((i for i, row in enumerate(messages) if row.get("role") == "user"), default=-1)
    if any(row.get("role") == "tool" for row in messages[last_user + 1:]):
        return {"role": "assistant", "content": "I started the mission and will verify its work."}
    available = {row.get("function", {}).get("name") for row in body.get("tools") or []}
    if "tool_call" not in available:
        raise ValueError("gateway turn did not advertise Tool Search")
    call = {"id": "start-once", "type": "function", "function": {
        "name": "tool_call", "arguments": json.dumps({"calls": [{
            "name": "nara_mission_start", "arguments": {
                "objective": OBJECTIVE, "completion_criteria": CRITERIA,
            },
        }]})}}
    return {"role": "assistant", "content": None, "tool_calls": [call]}


async def _chat(adapter) -> dict[str, Any]:
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    app = web.Application()
    app.router.add_post("/api/sessions/{session_id}/chat", adapter._handle_session_chat)
    async with TestClient(TestServer(app)) as client:
        response = await client.post(
            f"/api/sessions/{SESSION_ID}/chat",
            json={"message": (
                "Crie uma missão persistente com este objetivo exato: "
                f"{OBJECTIVE}. Use este critério exato: {CRITERIA[0]}. "
                "Registre a missão e informe seu ID; ainda não declare o trabalho concluído."
            )},
            headers={"Authorization": f"Bearer {adapter._api_key}"})
        payload = await response.json()
        if response.status != 200:
            raise RuntimeError(f"gateway chat returned {response.status}: {payload}")
        return payload


def run(output: Path, *, ollama_model: str | None = None) -> dict[str, Any]:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    profile = output / "profile"
    profile.mkdir()
    previous_home = os.environ.get("NARA_HOME")
    os.environ["NARA_HOME"] = str(profile)
    report: dict[str, Any] = {"status": "blocked", "gate": "gateway chat starts a durable mission",
                               "model": ollama_model or "scripted-local-fixture",
                               "profile_scope": "isolated", "model_selection_proven": False,
                               "server_model_attested": False, "cost_status": "unknown"}
    db = adapter = None
    try:
        from gateway.config import PlatformConfig
        from gateway.platforms.api_server import APIServerAdapter
        from nara_cli.goals import load_goal
        from nara_state import SessionDB
        from plugins.mission_control.store import MissionStore
        from run_agent import AIAgent

        db = SessionDB(profile / "state.db")
        db.create_session(SESSION_ID, "api_server")
        adapter = APIServerAdapter(PlatformConfig(enabled=True, extra={"key": "test-gateway-key-long-enough"}))
        adapter._session_db = db
        adapter._api_key = "test-gateway-key-long-enough"
        server = (nullcontext(("http://127.0.0.1:11434/v1", []))
                  if ollama_model else _model_server(_reply))
        with server as (base_url, calls):
            def make_agent(**kwargs):
                return AIAgent(provider="custom", base_url=base_url, api_key="fixture",
                               model=ollama_model or "fixture-model", quiet_mode=True,
                               max_iterations=4, skip_context_files=True, skip_memory=True,
                               save_trajectories=False, enabled_toolsets=["mission_control"],
                               session_db=db, session_id=kwargs["session_id"], platform="api_server")

            adapter._create_agent = make_agent
            chat = asyncio.run(_chat(adapter))
        store = MissionStore.open_default()
        missions = store.list()
        if len(missions) != 1:
            raise RuntimeError("gateway did not create exactly one mission")
        mission = missions[0]
        events = store.events(mission.mission_id)
        report["observed_objective"] = mission.objective
        report["observed_criteria"] = mission.completion_criteria
        cli_show = _cli(_env(profile), "show", mission.mission_id, "--events")
        with _dashboard(output, _env(profile), "gateway-after") as (port, token):
            dashboard_status, dashboard = _get(
                port, f"/api/plugins/mission-control/missions/{mission.mission_id}", token)
        goal = load_goal(SESSION_ID)
        if (chat.get("status") != "completed" or mission.objective != OBJECTIVE
                or mission.completion_criteria != CRITERIA
                or mission.status.value != "running" or mission.goal_ref.get("session_id") != SESSION_ID
                or goal is None or goal.goal != OBJECTIVE or dashboard_status != 200
                or dashboard["events"] != cli_show["events"]
                or [event.event_type for event in events] != [
                    "mission.created", "mission.goal_bound", "mission.status_changed", "mission.status_changed"]
                or (not ollama_model and len(calls) < 2)):
            raise RuntimeError("gateway, mission store, goal, CLI and dashboard disagree")
        report.update(status="passed", mission_id=mission.mission_id,
                      session_id=SESSION_ID, mission_event_count=len(events),
                      model_requests=len(calls) if not ollama_model else None,
                      cli_dashboard_event_log_equal=True,
                      model_selection_proven=bool(ollama_model),
                      selection_guided_by_explicit_request=bool(ollama_model))
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        report["reason"] = str(exc)
    finally:
        if adapter is not None:
            adapter._response_store.close()
            adapter._run_idempotency_store.close()
        if db is not None:
            db.close()
        if previous_home is None:
            os.environ.pop("NARA_HOME", None)
        else:
            os.environ["NARA_HOME"] = previous_home
        (output / "result.json").write_text(
            json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--ollama-model")
    args = parser.parse_args()
    outcome = run(args.output, ollama_model=args.ollama_model)
    print(json.dumps(outcome, ensure_ascii=False, sort_keys=True))
    return 0 if outcome["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
