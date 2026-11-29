"""Exercise two Telegram polling turns across a gateway process restart."""
import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs

from evals.mission_gateway_turn_gate.run import MISSION_ID, _model_server
from evals.mission_surface_gate.run import REPO, _cli, _env

TOKEN = "123456789:local_fixture_only"
CHAT = {"id": 321, "first_name": "Local", "type": "private"}
BOT = {"id": 123456789, "is_bot": True, "first_name": "Fixture", "username": "fixture_bot"}


@contextmanager
def bot_api(turn):
    replied = threading.Event()
    methods = set()
    delivered = False
    marker = f"Turno {turn}. Retome a missão {MISSION_ID}."
    message = {"message_id": turn, "date": int(time.time()), "chat": CHAT,
               "from": {"id": CHAT["id"], "is_bot": False, "first_name": "Local"}, "text": marker}

    def updates(fields):
        nonlocal delivered
        time.sleep(0.15)
        if delivered or int(fields.get("offset", 0)) > turn:
            return []
        delivered = True
        return [{"update_id": turn, "message": message}]

    def outbound(fields):
        if int(fields["chat_id"]) == CHAT["id"] and "Missão retomada" in fields["text"]:
            replied.set()
        return {**message, "from": BOT, "message_id": 100 + turn, "text": fields["text"]}

    routes = dict.fromkeys(("deleteWebhook", "setMyCommands", "sendChatAction", "setMessageReaction"),
                           lambda _fields: True)
    routes.update(getMe=lambda _fields: BOT, getUpdates=updates, sendMessage=outbound, editMessageText=outbound)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            method = self.path.removeprefix(f"/bot{TOKEN}/")
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            fields = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
            methods.add(method)
            handler = routes.get(method)
            if handler is None:
                self.send_error(404, "Unsupported fixture method")
                return
            body = json.dumps({"ok": True, "result": handler(fields)}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/bot", replied, methods, marker
        finally:
            server.shutdown()
            thread.join()


def run_turn(output, env, turn, model_url, calls):
    profile = output / "profile"
    with bot_api(turn) as (bot_url, replied, methods, marker):
        config = {"model": {"provider": "custom", "default": "fixture-model",
                            "api_key": "fixture", "base_url": model_url, "context_length": 128000},
                  "platform_toolsets": {"telegram": ["mission_control"]},
                  "platforms": {"telegram": {"enabled": True, "extra": {"base_url": bot_url}}},
                  "streaming": {"enabled": False}}
        (profile / "config.yaml").write_text(json.dumps(config))
        start = len(calls)
        with (output / f"gateway-{turn}.log").open("w") as log:
            proc = subprocess.Popen([sys.executable, "-m", "nara_cli.main", "gateway", "run"],
                                    cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                for _ in range(180):
                    if proc.poll() is not None or replied.wait(0.5):
                        break
                if not replied.is_set():
                    raise RuntimeError(f"Turn {turn} received no final Telegram reply; see {log.name}")
            finally:
                proc.terminate()
                try:
                    proc.wait(20)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        tool_results = [msg for body in calls[start:] for msg in body.get("messages", [])
                        if msg.get("role") == "tool" and MISSION_ID in str(msg.get("content"))]
        if not tool_results or not any(marker in str(body) for body in calls[start:]):
            raise RuntimeError(f"Turn {turn} did not reach the model and mission tool")
        mission = _cli(env, "show", MISSION_ID, "--events")
        session_id = mission["goal_ref"]["session_id"]
        goal = verify_transcript(profile, mission, turn)
        if mission["status"] != "running" or goal["goal"] != mission["objective"]:
            raise RuntimeError("Session goal and mission objective disagree")
        return mission, {"turn": turn, "gateway_pid": proc.pid, "bot_methods": sorted(set(methods)),
                      "model_requests": len(calls) - start, "session_id": session_id,
                      "goal_created_at": goal["created_at"]}


def run(output):
    profile = output / "profile"
    profile.mkdir(parents=True, exist_ok=False)
    env = _env(profile)
    env.update(HOME=str(profile), TELEGRAM_BOT_TOKEN=TOKEN, TELEGRAM_ALLOWED_USERS=str(CHAT["id"]),
               NARA_RUNTIME_DIR=str(output / "runtime"), NARA_TELEGRAM_DISABLE_FALLBACK_IPS="1",
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
               NO_PROXY="127.0.0.1,localhost", PYTHONUNBUFFERED="1")
    _cli(env, "create", "Resume the Telegram mission", "--criterion", "Keep the same goal",
         "--mission-id", MISSION_ID, "--idempotency-key", "telegram-create")
    turns = []
    snapshots = []
    with _model_server() as (model_url, calls):
        for turn in (1, 2):
            mission, receipt = run_turn(output, env, turn, model_url, calls)
            snapshots.append(mission)
            turns.append(receipt)
    first, second = snapshots
    if first["events"] != second["events"] or len(first["events"]) != 4:
        raise RuntimeError("Mission event history changed after the second turn")
    if (turns[0]["session_id"] != turns[1]["session_id"]
            or turns[0]["goal_created_at"] != turns[1]["goal_created_at"]
            or [row["event_type"] for row in first["events"]].count("mission.goal_bound") != 1):
        raise RuntimeError("Goal or session identity changed")
    return {"status": "passed", "turns": turns, "mission_id": MISSION_ID,
            "event_ids": [row["event_id"] for row in first["events"]]}


def verify_transcript(profile, mission, turn):
    session_id = mission["goal_ref"]["session_id"]
    with sqlite3.connect(f"file:{profile / 'state.db'}?mode=ro", uri=True) as db:
        rows = db.execute("SELECT role, content FROM messages WHERE session_id=? ORDER BY id",
                          (session_id,)).fetchall()
        goal_row = db.execute("SELECT value FROM state_meta WHERE key=?", (f"goal:{session_id}",)).fetchone()
    users = [content for role, content in rows if role == "user"]
    receipts = [json.loads(content) for role, content in rows if role == "tool"]
    expected = [f"Turno {i}. Retome a missão {MISSION_ID}." for i in range(1, turn + 1)]
    if (users != expected or len(receipts) != turn or goal_row is None
            or any(r.get("mission_id") != MISSION_ID or r.get("session_id") != session_id
                   or r.get("status") != "running" or r.get("event_count") != len(mission["events"])
                   for r in receipts)):
        raise RuntimeError("Persisted user messages, tool receipts or session goal disagree")
    return json.loads(goal_row[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    directory = parser.parse_args().output.resolve()
    result = run(directory)
    (directory / "result.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))
