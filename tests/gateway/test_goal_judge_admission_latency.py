"""A slow goal judge cannot keep a completed local prompt's admission open."""
import asyncio
from contextlib import closing, suppress
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import threading

from tests.gateway.fixtures.local_recovery_probe import Model, child_env, daemon, rpc, websocket
from tests.waiting import async_wait_until


class GoalModel(Model):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not body.get("messages"):
            self.send_error(404)
            return
        self.server.requests.append(body["model"])
        if body["model"] == "judge-model":
            prompt = body["messages"][-1]["content"]
            if "REPLY_FIRST" in prompt:
                self.server.blocked.set()
                self.server.release.wait(30)
                content = '{"verdict":"continue","reason":"LATE_VERDICT"}'
            else:
                content = '{"verdict":"done","reason":"FOLLOWER_VERDICT"}'
        else:
            text = next(m["content"] for m in reversed(body["messages"]) if m["role"] == "user")
            content = "REPLY_" + text
        message = {"role": "assistant", "content": content}
        payload = {"id": "local", "choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}
        data = json.dumps(payload).encode()
        kind = "application/json"
        if body.get("stream"):
            payload["choices"][0]["delta"] = payload["choices"][0].pop("message")
            data = f"data: {json.dumps(payload)}\n\ndata: [DONE]\n\n".encode()
            kind = "text/event-stream"
        with suppress(BrokenPipeError, ConnectionResetError):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        if "LATE_VERDICT" in content:
            self.server.late_replied.set()


def test_goal_judge_deadline_releases_local_admissions_and_fences_late_verdict(tmp_path):
    root = Path(__file__).resolve().parents[2]
    home, user = tmp_path / "state", tmp_path / "user"
    home.mkdir(mode=0o700)
    user.mkdir()
    model = ThreadingHTTPServer(("127.0.0.1", 0), GoalModel)
    model.requests = []
    model.blocked, model.release, model.late_replied = (threading.Event() for _ in range(3))
    thread = threading.Thread(target=model.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{model.server_port}/v1"
    (home / "config.yaml").write_text(json.dumps({
        "gateway": {"multiplex_profiles": False},
        "model": {"provider": "custom", "default": "main-model", "base_url": base},
        "auxiliary": {"title_generation": {"enabled": False}, "goal_judge": {
            "provider": "custom", "model": "judge-model", "base_url": base,
            "api_key": "loopback-only", "timeout": 30,
        }},
        "platform_toolsets": {"gui": []},
        "streaming": {"enabled": False},
    }))
    env = child_env() | dict(HOME=str(user), USERPROFILE=str(user), NARA_HOME=str(home),
        PYTHONPATH=str(root), OPENAI_API_KEY="loopback-only", OPENAI_BASE_URL=base, PYTHONUNBUFFERED="1")

    def admissions():
        with closing(sqlite3.connect(f'file:{home / "state.db"}?mode=ro', uri=True)) as db:
            return dict(db.execute("SELECT request_id, status FROM session_admissions"))

    def goal_state():
        with closing(sqlite3.connect(f'file:{home / "state.db"}?mode=ro', uri=True)) as db:
            (raw,) = db.execute("SELECT value FROM state_meta WHERE key LIKE 'goal:%'").fetchone()
            return json.loads(raw)

    async def drive(desc):
        async with websocket(home, desc) as ws:
            created = await rpc(ws, "session.create", request_id="goal-judge", source="gui",
                                cwd=str(home), toolsets=[])
            sid = created["result"]["session_id"]
            goal = await rpc(ws, "session.automation", session_id=sid, kind="goal", call="set",
                             args=["Check the report"])
            assert "result" in goal, goal
        # A separate viewer lets the gateway drive the judge.
        async with websocket(home, desc) as ws:
            await rpc(ws, "session.resume", session_id=sid)
            first = await rpc(ws, "prompt.submit", session_id=sid, submission_id="first", text="FIRST")
            assert first.get("result", {}).get("status") == "queued", first
            assert await asyncio.to_thread(model.blocked.wait, 15), model.requests
            await async_wait_until(lambda: admissions().get("first") == "terminal", timeout=13,
                                   what="first prompt terminal while its judge is held")
            pending_goal = goal_state()
            assert pending_goal["status"] == "active"
            assert not pending_goal["last_reason"] and pending_goal["turns_used"] == 0
            assert admissions() == {"first": "terminal"}
            follower = await rpc(ws, "prompt.submit", session_id=sid, submission_id="follower", text="FOLLOWER")
            assert follower.get("result", {}).get("status") == "queued", follower
            await async_wait_until(lambda: admissions().get("follower") == "terminal", timeout=13,
                                   what="follower terminal while the first judge is still held")
            assert goal_state()["status"] == "done"
            assert goal_state()["last_reason"] == "FOLLOWER_VERDICT"
            model.release.set()
            assert await asyncio.to_thread(model.late_replied.wait, 6)
            assert goal_state()["last_reason"] == "FOLLOWER_VERDICT"
            assert admissions() == {"first": "terminal", "follower": "terminal"}
            assert model.requests == ["main-model", "judge-model", "main-model", "judge-model"]

    try:
        with daemon(root, home, env, barrier=False) as (_proc, desc):
            asyncio.run(drive(desc))
    finally:
        model.release.set()
        model.shutdown()
        model.server_close()
        thread.join(timeout=5)
