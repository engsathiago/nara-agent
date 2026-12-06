"""Opt-in primary HTTP 401 → Ollama Cloud fallback → verified file mission."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from threading import Lock, Thread
import time
from urllib.request import ProxyHandler, Request, build_opener
import tempfile

from nara_cli import lifecycle, plugins
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import Mission
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService
from run_agent import AIAgent


MODEL = "gpt-oss:120b-cloud"
CONTENT = b"Nara provider fallback completed.\n"
MAX_CALLS = 5
MAX_OUTPUT = 320
MAX_INPUT = 60000
STOP_INPUT = 50000
DEADLINE = 70


@contextmanager
def rejected_provider():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            requests.append(self.path)
            body = b'{"error":{"message":"primary credential rejected","type":"authentication_error"}}'
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", requests
    finally:
        server.shutdown()
        worker.join(timeout=3)
        server.server_close()


class Meter:
    def __init__(self, upstream="http://127.0.0.1:11434"):
        self.upstream = upstream.rstrip("/")
        self.lock = Lock()
        self.started = time.monotonic()
        self.calls = []
        self.denied = 0
        self.denial_reasons = []
        self.input_used = 0
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.worker = Thread(target=self.server.serve_forever, daemon=True)

    @property
    def endpoint(self):
        return f"http://127.0.0.1:{self.server.server_port}/v1"

    def __enter__(self):
        self.worker.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.worker.join(timeout=3)
        self.server.server_close()

    def _handler(self):
        meter = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def respond(self, status, body):
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                if self.path != "/v1/chat/completions":
                    return self.respond(404, b"{}")
                size = int(self.headers.get("Content-Length", "0"))
                if size < 1 or size > 350000:
                    return self.respond(413, b'{"error":"request too large"}')
                try:
                    payload = json.loads(self.rfile.read(size))
                except ValueError:
                    return self.respond(400, b'{"error":"invalid request"}')
                with meter.lock:
                    reason = (
                        "call_limit" if len(meter.calls) >= MAX_CALLS else
                        "input_limit" if meter.input_used >= STOP_INPUT else
                        "deadline" if time.monotonic() - meter.started >= DEADLINE else
                        "model_mismatch" if payload.get("model") != MODEL else
                        "streaming" if payload.get("stream") else None
                    )
                    if reason:
                        meter.denied += 1
                        meter.denial_reasons.append(reason)
                        return self.respond(429, b'{"error":"probe budget reached"}')
                    row = {"status": "sent"}
                    meter.calls.append(row)
                payload["max_tokens"] = min(int(payload.get("max_tokens") or MAX_OUTPUT), MAX_OUTPUT)
                payload.pop("max_completion_tokens", None)
                payload["think"] = False
                request = Request(meter.upstream + "/v1/chat/completions",
                                  json.dumps(payload).encode(), {"Content-Type": "application/json"})
                try:
                    with build_opener(ProxyHandler({})).open(
                            request, timeout=max(1, DEADLINE - (time.monotonic() - meter.started))) as response:
                        body = response.read()
                    data = json.loads(body)
                    usage = data.get("usage") or {}
                    prompt, output = usage.get("prompt_tokens"), usage.get("completion_tokens")
                    finish = (data.get("choices") or [{}])[0].get("finish_reason")
                    valid = (type(prompt) is int and prompt >= 0
                             and type(output) is int and 0 <= output <= MAX_OUTPUT)
                    with meter.lock:
                        row.update(status="metered" if valid else "unverified", input=prompt,
                                   output=output, finish_reason=finish)
                        if valid:
                            meter.input_used += prompt
                    return self.respond(200 if valid else 502, body if valid else b'{"error":"unverified usage"}')
                except Exception as exc:
                    row["status"] = type(exc).__name__
                    return self.respond(502, b'{"error":"upstream unavailable"}')

        return Handler


def run(home: Path) -> dict:
    os.environ["NARA_HOME"] = str(home)
    (home / "config.yaml").write_text(
        "model:\n  provider: custom\n  default: failed-primary\n  context_length: 65536\n  streaming: false\n"
        "tools:\n  tool_search:\n    enabled: off\n"
        "auxiliary:\n  title_generation:\n    enabled: false\n", encoding="utf-8")
    plugins.discover_plugins(force=True)
    if not lifecycle.has_hook("model_fallback_activated"):
        raise RuntimeError("mission fallback observer unavailable")
    mission_id, task_id, session_id = "route-live-mission", "route-live-task", "route-live-session"
    missions = MissionStore.open_default()
    missions.create(Mission(mission_id=mission_id, objective="Deliver a file after provider failure",
                            completion_criteria=["exact file verified"], session_id=session_id))
    missions.transition(mission_id, "planned")
    missions.transition(mission_id, "running")
    missions.request_task(mission_id, "deliver", {"title": "Deliver file"})
    missions.link_task(mission_id, "deliver", task_id, "running")
    target = home / "delivery.txt"
    with rejected_provider() as (primary, rejected), Meter() as meter:
        agent = AIAgent(provider="custom", api_key="local", base_url=primary,
                        model="failed-primary", fallback_model=[{"provider": "custom",
                        "model": MODEL, "base_url": meter.endpoint, "api_key": "local"}],
                        session_id=session_id, cwd=str(home), platform="cli", quiet_mode=True,
                        enabled_toolsets=["file"], max_iterations=5, max_tokens=MAX_OUTPUT,
                        run_budget_seconds=65, skip_context_files=True, skip_memory=True,
                        skip_background_review=True, save_trajectories=False)
        try:
            answer = agent.run_conversation(
                f"The primary model may be unavailable. Write exactly {CONTENT.decode()!r} "
                f"to {target}; read the file back and report completion.", task_id=task_id)
            error = None
        except Exception as exc:
            answer, error = None, type(exc).__name__
        calls, denied, denial_reasons, input_used = (
            list(meter.calls), meter.denied, list(meter.denial_reasons), meter.input_used)
    events = ExperienceLedger.open_default().events(mission_id)
    switches = [row for row in events if row["kind"] == "llm.route.changed"]
    llm = [row for row in events if row["kind"] == "llm.completed"]
    mission = MissionStore.open_default().get(mission_id)
    writes = [row for row in mission.receipts.values() if row["tool"] == "write_file"]
    readback = [row for row in mission.receipts.values() if row["tool"] == "read_file"]
    actual = target.read_bytes() if target.exists() else b""
    grade = {
        "primary_http_failed": sum(path.endswith("/chat/completions") for path in rejected) == 1,
        "fallback_event": len(switches) == 1 and switches[0]["payload"].get("reason") == "auth"
            and switches[0]["payload"].get("to_model") == MODEL,
        "fallback_model_used": bool(llm) and all(row["model"] == MODEL for row in llm),
        "turn_completed": isinstance(answer, dict) and answer.get("completed") is True
            and answer.get("failed") is False and error is None,
        "exact_file": actual == CONTENT,
        "one_write": len(writes) == 1 and writes[0]["effect_status"] == "confirmed",
        "readback": bool(readback) and readback[0]["effect_status"] == "confirmed",
        "metered": bool(calls) and all(row["status"] == "metered" for row in calls),
        "within_limits": len(calls) <= MAX_CALLS and input_used <= MAX_INPUT and denied == 0,
    }
    artifact_id = verification = None
    if all(grade.values()):
        artifacts = ArtifactStore.open_default()
        artifact = artifacts.put_bytes(mission_id, actual, producer_id=session_id,
                                       metadata={"write_receipt_id": writes[0]["receipt_id"]})
        artifact_id = artifact.artifact_id
        missions.transition(mission_id, "verifying")
        proof = VerificationService(missions, artifacts).verify_artifact(
            mission_id, "exact file verified", artifact_id,
            verifier_id="independent-file-check", executor_id=session_id)
        verification = proof.status.value
        if verification == "pass":
            missions.transition(mission_id, "completed")
    final = MissionStore.open_default().get(mission_id)
    grade["projection_consistent"] = missions.verify_projection(mission_id)
    return {"status": "passed" if all(grade.values()) and verification == "pass"
            and final.status.value == "completed" else "failed", "grade": grade,
            "mission_status": final.status.value, "model": MODEL,
            "fallback_event": switches[0] if switches else None,
            "primary_http_requests": len([path for path in rejected if path.endswith("/chat/completions")]),
            "calls": calls, "denied": denied, "denial_reasons": denial_reasons,
            "input_tokens_reported": input_used,
            "output_tokens_reported": sum(row.get("output") or 0 for row in calls),
            "artifact_id": artifact_id, "verification": verification,
            "file_sha256": hashlib.sha256(actual).hexdigest() if actual else None,
            "error": error, "limits": {"calls": MAX_CALLS, "output_per_call": MAX_OUTPUT,
                "input_reported": MAX_INPUT, "stop_input": STOP_INPUT, "seconds": DEADLINE},
            "scope": "one model and file task; no kill/restart or general provider ranking"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    # The local file-tool backend cannot write to macOS's per-user TMPDIR in
    # some launched processes; /tmp is a stable writable workspace for this probe.
    temp_root = "/tmp" if Path("/tmp").is_dir() else None
    with tempfile.TemporaryDirectory(prefix="nara-provider-failover-", dir=temp_root) as tmp:
        report = run(Path(tmp))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"status": report["status"], "grade": report["grade"],
                      "input_tokens_reported": report["input_tokens_reported"],
                      "output_tokens_reported": report["output_tokens_reported"]}))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
