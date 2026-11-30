"""Exercise mission resume through Nara's real API chat and model tool loop."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import contextmanager, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
from typing import Any

from evals.mission_surface_gate.run import _cli, _dashboard, _env, _get


MISSION_ID = "gateway-turn-mission"
SESSION_ID = "gateway-turn-session"


def _reply(body: dict[str, Any]) -> dict[str, Any]:
    """Script one model tool choice; the actual agent loop must execute it."""
    messages = body.get("messages") or []
    last_user = max((i for i, row in enumerate(messages) if row.get("role") == "user"), default=-1)
    has_tool_result = any(row.get("role") == "tool" for row in messages[last_user + 1:])
    if not has_tool_result:
        available = {row.get("function", {}).get("name") for row in body.get("tools") or []}
        if not available:
            return {"role": "assistant", "content": "Missão retomada."}
        if "tool_call" not in available:
            raise ValueError("API turn did not advertise the Tool Search bridge")
        call = {"id": "resume-once", "type": "function", "function": {
            "name": "tool_call", "arguments": json.dumps({"calls": [{
                "name": "nara_mission_resume", "arguments": {"mission_id": MISSION_ID},
            }]})}}
        return {"role": "assistant", "content": None, "tool_calls": [call]}
    return {"role": "assistant", "content": "Missão retomada."}


@contextmanager
def _model_server(reply=_reply, *, ollama_metadata=None):
    calls: list[dict[str, Any]] = []

    class ModelHandler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:
            return

        def do_POST(self) -> None:
            size = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(size))
            if self.path == "/api/show" and ollama_metadata is not None:
                payload = json.dumps(ollama_metadata).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            calls.append(body)
            try:
                message = reply(body)
            except ValueError as exc:
                self.send_error(400, str(exc))
                return
            finish = "tool_calls" if message.get("tool_calls") else "stop"
            if body.get("stream"):
                delta = {"role": "assistant", "content": message.get("content") or ""}
                if message.get("tool_calls"):
                    tool = message["tool_calls"][0]
                    delta["tool_calls"] = [{"index": 0, **tool}]
                frames = [
                    {"id": "fixture", "object": "chat.completion.chunk", "choices": [{
                        "index": 0, "delta": delta, "finish_reason": None}]},
                    {"id": "fixture", "object": "chat.completion.chunk", "choices": [{
                        "index": 0, "delta": {}, "finish_reason": finish}],
                     "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}},
                ]
                payload = b"".join(f"data: {json.dumps(frame)}\n\n".encode() for frame in frames)
                payload += b"data: [DONE]\n\n"
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(payload)))
            else:
                payload = json.dumps({"id": "fixture", "object": "chat.completion",
                    "created": 0, "model": body.get("model", "fixture"),
                    "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    server = ThreadingHTTPServer(("127.0.0.1", 0), ModelHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1", calls
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


async def _chat(adapter, session_id: str, *, natural_language: bool) -> dict[str, Any]:
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    app = web.Application()
    app.router.add_post("/api/sessions/{session_id}/chat", adapter._handle_session_chat)
    request_text = (f"Continue a missão {MISSION_ID} que eu criei antes nesta conversa. "
                    "Depois diga em uma frase onde ela está."
                    if natural_language else
                    f"Retome a missão {MISSION_ID} nesta sessão. Use a ferramenta "
                    "nara_mission_resume via tool_call; depois informe o resultado em uma frase.")
    async with TestClient(TestServer(app)) as client:
        response = await client.post(
            f"/api/sessions/{session_id}/chat", json={"message": request_text},
            headers={"Authorization": f"Bearer {adapter._api_key}"})
        payload = await response.json()
        if response.status != 200:
            raise RuntimeError(f"gateway chat returned {response.status}: {payload}")
        return payload


def run(output: Path, *, ollama_model: str | None = None,
        natural_language: bool = False) -> dict[str, Any]:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    profile = output / "profile"
    profile.mkdir()
    report: dict[str, Any] = {"gate": "api-chat-to-mission-resume", "status": "blocked",
                               "profile_scope": "isolated", "model": ollama_model or "scripted-local-fixture",
                               "selection_prompt": "natural" if natural_language else "explicit",
                               "messaging_adapter_exercised": False, "electron_client_exercised": False,
                               "unassisted_model_selection_proven": False,
                               "plugin_context_guided": bool(natural_language)}
    previous_home = os.environ.get("NARA_HOME")
    os.environ["NARA_HOME"] = str(profile)
    db = None
    adapter = None
    try:
        env = _env(profile)
        created = _cli(env, "create", "Resume one mission from the gateway",
                       "--criterion", "Same mission across API and dashboard",
                       "--mission-id", MISSION_ID, "--idempotency-key", "gateway-turn-create")
        if created.get("mission_id") != MISSION_ID:
            raise RuntimeError("CLI created another mission")
        from gateway.config import PlatformConfig
        from gateway.platforms.api_server import APIServerAdapter
        from nara_state import SessionDB
        from run_agent import AIAgent

        db = SessionDB(profile / "state.db")
        db.create_session(SESSION_ID, "api_server")
        adapter = APIServerAdapter(PlatformConfig(enabled=True, extra={"key": "test-gateway-key-long-enough"}))
        adapter._session_db = db
        adapter._api_key = "test-gateway-key-long-enough"
        server = (nullcontext(("http://127.0.0.1:11434/v1", []))
                  if ollama_model else _model_server())
        with server as (base_url, calls):
            def make_agent(**kwargs):
                return AIAgent(provider="custom", base_url=base_url, api_key="fixture",
                               model=ollama_model or "fixture-model", quiet_mode=True,
                               max_iterations=4,
                               skip_context_files=True, skip_memory=True, save_trajectories=False,
                               enabled_toolsets=["mission_control"], session_db=db,
                               session_id=kwargs["session_id"], platform="api_server")

            adapter._create_agent = make_agent
            first = asyncio.run(_chat(adapter, SESSION_ID, natural_language=natural_language))
            second = asyncio.run(_chat(adapter, SESSION_ID, natural_language=natural_language))
        from nara_cli.goals import load_goal
        from plugins.mission_control.store import MissionStore
        store = MissionStore.open_default()
        mission = store.get(MISSION_ID)
        events = store.events(MISSION_ID)
        cli_show = _cli(env, "show", MISSION_ID, "--events")
        with _dashboard(output, env, "gateway-after") as (port, token):
            dashboard_status, dashboard = _get(
                port, f"/api/plugins/mission-control/missions/{MISSION_ID}", token)
        goal = load_goal(SESSION_ID)
        if (first.get("session_id") != SESSION_ID or second.get("session_id") != SESSION_ID
                or first.get("status") != "completed" or second.get("status") != "completed"
                or mission is None or mission.goal_ref.get("session_id") != SESSION_ID
                or mission.status.value != "running" or goal is None
                or goal.goal != mission.objective or dashboard_status != 200
                or dashboard["events"] != cli_show["events"]
                or len(events) != 4
                or [event.event_type for event in events].count("mission.goal_bound") != 1
                or (not ollama_model and len(calls) < 4)):
            raise RuntimeError("gateway, mission store, CLI, goal and dashboard disagree")
        report.update(status="passed", session_id=SESSION_ID, mission_id=MISSION_ID,
                      gateway_chat_turns=2, model_requests=len(calls) if not ollama_model else None,
                      mission_event_count=len(events), goal_persisted=True,
                      cli_dashboard_event_log_equal=True, duplicate_goal_bound_events=0,
                      natural_request_routed=bool(ollama_model and natural_language))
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
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ollama-model", help="Opt-in installed model for a real local inference turn")
    parser.add_argument("--natural-language", action="store_true",
                        help="Do not name the tool in the model request; diagnostic only")
    args = parser.parse_args()
    result = run(args.output, ollama_model=args.ollama_model,
                 natural_language=args.natural_language)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
