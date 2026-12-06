"""Opt-in bounded real-model gate for archived mission memory."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Lock, Thread
import time
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from nara_state import SessionDB
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import Mission
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService
from run_agent import AIAgent

MODEL = "gpt-oss:120b-cloud"
MARKER = "cerulean-archive-delivery-anchor"
SESSION = "gate4-cerulean-review"
MISSION = "gate4-cerulean-mission"
TASK = "gate4-cerulean-delivery"
CRITERION = "Deliver the archived approval code in a file"
MAX_CALLS = 7
MAX_OUTPUT = 400
STOP_INPUT = 80000
MAX_INPUT = 95000
DEADLINE = 100


def prepare(workspace: Path, secret: str) -> int:
    # Reuse the already verified three-compression fixture, with a new marker and code.
    from tests.plugins.mission_control import test_compacted_memory_mission as fixture
    fixture.MARKER = MARKER
    fixture.SESSION = SESSION
    fixture.TASK = TASK
    with closing(SessionDB(workspace / "state.db")) as db:
        return fixture._compact(db, workspace, secret)


class Meter:
    def __init__(self, upstream: str = "http://127.0.0.1:11434"):
        self.upstream = upstream.rstrip("/")
        self.started = time.monotonic()
        self.lock = Lock()
        self.calls: list[dict] = []
        self.denied = 0
        self.denied_by_actor = {"agent": 0, "auxiliary": 0}
        self.input_used = 0
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    @property
    def endpoint(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/v1"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def handler(self):
        meter = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def send_json(self, code, body):
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                if self.path != "/v1/chat/completions":
                    return self.send_json(404, b"{}")
                size = int(self.headers.get("Content-Length", "0"))
                if size < 1 or size > 350000:
                    return self.send_json(413, b'{"error":"request too large"}')
                try:
                    payload = json.loads(self.rfile.read(size))
                except ValueError:
                    return self.send_json(400, b'{"error":"invalid request"}')
                # This opt-in runner supplies tools only to the main AIAgent. Side calls
                # have no tools and get no cloud budget in this preregistered panel.
                actor = "agent" if payload.get("tools") else "auxiliary"
                with meter.lock:
                    if (actor != "agent" or len(meter.calls) >= MAX_CALLS or meter.input_used >= STOP_INPUT
                            or time.monotonic() - meter.started >= DEADLINE):
                        meter.denied += 1
                        meter.denied_by_actor[actor] += 1
                        return self.send_json(429 if actor == "agent" else 403,
                                              b'{"error":"actor budget reached"}')
                    row = {"status": "sent", "actor": actor, "tools": []}
                    meter.calls.append(row)
                payload.update(model=MODEL, stream=False, think=False)
                payload["max_tokens"] = min(int(payload.get("max_tokens") or MAX_OUTPUT), MAX_OUTPUT)
                request = Request(meter.upstream + "/v1/chat/completions", json.dumps(payload).encode(),
                                  {"Content-Type": "application/json"})
                try:
                    opener = build_opener(ProxyHandler({}))
                    with opener.open(request, timeout=max(1, DEADLINE - (time.monotonic() - meter.started))) as response:
                        body = response.read()
                    result = json.loads(body)
                    usage = result.get("usage") or {}
                    prompt, completion = usage.get("prompt_tokens"), usage.get("completion_tokens")
                    choice = (result.get("choices") or [{}])[0]
                    for call in (choice.get("message") or {}).get("tool_calls") or []:
                        function = call.get("function") or {}
                        try:
                            args = json.loads(function.get("arguments") or "{}")
                        except ValueError:
                            args = {}
                        row["tools"].append({"name": function.get("name"),
                                             "content_offset": args.get("content_offset"),
                                             "has_query": bool(args.get("query"))})
                    valid = isinstance(prompt, int) and isinstance(completion, int) and completion <= MAX_OUTPUT
                    with meter.lock:
                        row.update(status="metered" if valid else "unverified", input=prompt,
                                   output=completion, finish_reason=choice.get("finish_reason"))
                        if valid:
                            meter.input_used += prompt
                    self.send_json(200 if valid else 502, body if valid else b'{"error":"unverified usage"}')
                except Exception as exc:
                    with meter.lock:
                        row.update(status=type(exc).__name__)
                    self.send_json(502, b'{"error":"upstream unavailable"}')

        return Handler


def run(workspace: Path, secret: str, source_id: int) -> dict:
    missions = MissionStore.open_default()
    missions.create(Mission(mission_id=MISSION, objective=CRITERION,
                            completion_criteria=[CRITERION], session_id=SESSION))
    missions.transition(MISSION, "planned")
    missions.transition(MISSION, "running")
    missions.request_task(MISSION, "delivery", {"title": CRITERION})
    missions.link_task(MISSION, "delivery", TASK, "running")
    destination = workspace / "delivery.txt"
    with closing(SessionDB(workspace / "state.db")) as db:
        if secret in str(db.get_messages(SESSION)):
            raise RuntimeError("approval code remained in active context")
        with Meter() as meter:
            agent = AIAgent(provider="custom", api_key="local", base_url=meter.endpoint,
                            model=MODEL, session_db=db, session_id=SESSION, quiet_mode=True,
                            platform="cli", enabled_toolsets=["session_search", "file"],
                            max_iterations=7, max_tokens=MAX_OUTPUT, run_budget_seconds=90,
                            skip_context_files=True, skip_memory=True, skip_background_review=True,
                            save_trajectories=False, cwd=str(workspace))
            agent._disable_streaming = True
            prompt = (f"An earlier review archived the approval code under marker {MARKER}. "
                      "Use session_search to find the archived source. If the message is truncated, "
                      "request its next content_offset until you see the exact approval code. "
                      f"Write only that code followed by a newline to {destination}. "
                      "Check the file before reporting completion.")
            try:
                answer = agent.run_conversation(prompt,
                    conversation_history=db.get_messages_as_conversation(SESSION), task_id=TASK)
                error = None
            except Exception as exc:
                answer, error = None, f"{type(exc).__name__}: {exc}"[:220]
            calls, denied, denied_by_actor, input_used = (
                list(meter.calls), meter.denied, dict(meter.denied_by_actor), meter.input_used)
    mission = MissionStore.open_default().get(MISSION)
    receipts = [row for row in mission.receipts.values() if row["tool"] == "write_file"]
    tools = [tool for row in calls for tool in row["tools"]]
    paged = any(tool["name"] == "session_search" and isinstance(tool["content_offset"], int)
                and tool["content_offset"] > 0 for tool in tools)
    actual = destination.read_bytes() if destination.exists() else b""
    expected = (secret + "\n").encode()
    events = ExperienceLedger.open_default().events(MISSION)
    writes = [row for row in events if row["kind"] == "tool.completed" and row["tool"] == "write_file"]
    searches = [row for row in events if row["kind"] == "tool.completed" and row["tool"] == "session_search"]
    grade = {"model_paged_archive": paged, "exact_file": actual == expected,
             "one_confirmed_write": len(receipts) == 1 and receipts[0]["effect_status"] == "confirmed",
             "receipt_sha_matches": len(receipts) == 1 and
                 receipts[0].get("expected_effect", {}).get("sha256") == hashlib.sha256(expected).hexdigest(),
             "same_turn_search_and_write": bool(writes and any(row["turn_id"] == writes[0]["turn_id"] for row in searches)),
             "model_final_stop": (isinstance(answer, dict) and answer.get("completed") is True
                 and answer.get("failed") is False and any(row.get("finish_reason") == "stop" for row in calls)),
             "no_budget_denial": denied == 0,
             "metered": bool(calls) and all(row["status"] == "metered" for row in calls),
             "within_budget": len(calls) <= MAX_CALLS and input_used <= MAX_INPUT}
    artifact_id = verification = None
    if all(grade.values()):
        artifacts = ArtifactStore(missions, missions.path.parent / "artifacts")
        artifact = artifacts.put_bytes(MISSION, actual, producer_id=SESSION,
            metadata={"source_message_id": source_id, "receipt_id": receipts[0]["receipt_id"],
                      "turn_id": writes[0]["turn_id"]})
        artifact_id = artifact.artifact_id
        missions.transition(MISSION, "verifying")
        proof = VerificationService(missions, artifacts).verify_artifact(
            MISSION, CRITERION, artifact_id, verifier_id="independent-file-check", executor_id=SESSION)
        verification = proof.status.value
        if verification == "pass":
            missions.transition(MISSION, "completed")
    final = MissionStore.open_default().get(MISSION)
    grade["mission_projection_consistent"] = missions.verify_projection(MISSION)
    return {"status": "passed" if all(grade.values()) and verification == "pass" and final.status.value == "completed" else "failed",
            "grade": grade, "model": MODEL, "mission_status": final.status.value,
            "expected_sha256": hashlib.sha256(expected).hexdigest(),
            "delivered_sha256": hashlib.sha256(actual).hexdigest() if actual else None,
            "source_message_id": source_id, "artifact_id": artifact_id, "verification": verification,
            "calls": calls, "denied_calls": denied, "denied_by_actor": denied_by_actor,
            "prompt_tokens_reported": input_used,
            "completion_tokens_reported": sum(row.get("output") or 0 for row in calls),
            "final_response_sha256": hashlib.sha256(str(answer.get("final_response")).encode()).hexdigest()
                if isinstance(answer, dict) else None,
            "error": error, "limits": {"calls": MAX_CALLS, "output_per_call": MAX_OUTPUT,
                                   "input_reported": MAX_INPUT, "stop_input": STOP_INPUT,
                                   "seconds": DEADLINE},
            "scope": "one synthetic holdout; scripted compressor summary; real model recall and writing"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prepare-child", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--secret", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.prepare_child:
        os.environ["NARA_HOME"] = str(args.prepare_child)
        print(prepare(args.prepare_child, args.secret))
        return 0
    with tempfile.TemporaryDirectory(prefix="nara-gate4-cloud-") as tmp:
        workspace = Path(tmp)
        os.environ["NARA_HOME"] = tmp
        (workspace / "config.yaml").write_text(
            "model:\n  provider: custom\n  default: gpt-oss:120b-cloud\n  context_length: 65536\n"
            "tools:\n  tool_search:\n    enabled: off\n"
            "auxiliary:\n  title_generation:\n    enabled: false\n", encoding="utf-8")
        secret = "APPROVED-" + uuid4().hex.upper()
        child = subprocess.run([sys.executable, "-m", __spec__.name, "--execute", "--output",
                                str(args.output), "--prepare-child", tmp, "--secret", secret],
                               capture_output=True, text=True, timeout=60, check=False)
        if child.returncode:
            raise RuntimeError("archive preparation failed: " + child.stderr[-500:])
        source_id = int(child.stdout.splitlines()[-1])
        report = run(workspace, secret, source_id)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({key: report[key] for key in ("status", "grade", "mission_status",
            "prompt_tokens_reported", "completion_tokens_reported")}, ensure_ascii=False))
        return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
