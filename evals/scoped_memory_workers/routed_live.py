"""One declared development task: controlled leader, real local routed worker.

Prepare first; --execute consumes that plan once. This is not a learning test.
Only synthetic profile data enters the bounded wire recording.
"""

import argparse
from contextlib import contextmanager
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import subprocess
import threading
import time
import uuid


MODEL = "qwen3.5:4b"
MIN_WORKER_CONTEXT = 64000
CALL_ID = "routed-live-delegation"
TEMPLATE = "SYNTHETIC-METRICS-SPECIALIST-ALPHA"
PARENT_ONLY = "SYNTHETIC-LIVE-PARENT-CONTEXT-741"
HOST_ONLY = "SYNTHETIC-LIVE-HOST-ONLY-936"
CAPTURE_BYTES = 262144
TASK_CONTEXT = (
    "The granted file /opt/nara-worker/context.json is a JSON object with a records array. "
    "Each record has memory_id and content. The content field is itself a JSON string. "
    "Use the terminal to read records[0].content, parse that JSON, and sum all numbers "
    "in its values array. Return only the integer total."
)


def _write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _identity():
    root = Path(__file__).resolve().parents[2]
    return {"commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True, timeout=15).strip(),
            "working_diff_sha256": hashlib.sha256(subprocess.check_output(["git", "diff", "HEAD"], cwd=root, timeout=15)).hexdigest(),
            "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


def prepare(output, image, docker_host):
    output.mkdir(parents=True, exist_ok=False)
    plan = {"development_only": True, "attempt_limit": 1, "worker_model": MODEL,
            "leader": "controlled HTTP calling the production delegate_task loop",
            "goal": "planilha dashboard métricas", "task_context": TASK_CONTEXT,
            "memory_content": {"values": [17, 23, 11], "unit": "items"}, "expected_answer": "51",
            "worker_max_iterations": 4, "worker_run_budget_seconds": 100,
            "min_worker_context": MIN_WORKER_CONTEXT,
            "image": image, "docker_host": docker_host, "planned_runtime": _identity(),
            "upstream": "http://127.0.0.1:11434", "capture_bytes_per_body": CAPTURE_BYTES,
            "holdout": False, "skill_promotion": False, "manual_retry": False,
            "runtime_note": "Record final runtime immediately before execution, after required integration fixes.",
            "checks": ["real local model metadata", "specialist prompt and terminal-only schema",
                       "exact sum", "no parent/host sentinel in child requests", "replay without inference",
                       "canonical Office task and lease", "only owned container absence"]}
    _write(output / "plan.json", plan)
    return plan


@contextmanager
def _recording_proxy(path):
    from agent.memory_provider import spawn_context_thread

    records, lock = [], threading.Lock()

    class Proxy(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def do_GET(self):
            self.forward()

        def do_POST(self):
            self.forward()

        def forward(self):
            if not self.path.startswith(("/api/", "/v1/")):
                self.send_error(404)
                return
            size = int(self.headers.get("Content-Length", "0"))
            if size > 1048576:
                self.send_error(413)
                return
            body = self.rfile.read(size)
            started = time.monotonic()
            record = {"method": self.command, "path": self.path, "request_bytes": len(body),
                      "request": body[:CAPTURE_BYTES].decode("utf-8", errors="replace"),
                      "request_truncated": len(body) > CAPTURE_BYTES}
            connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=110)
            captured, total = bytearray(), 0
            try:
                headers = {key: value for key, value in self.headers.items()
                           if key.lower() not in {"host", "connection", "transfer-encoding"}}
                connection.request(self.command, self.path, body=body or None, headers=headers)
                response = connection.getresponse()
                record.update(status=response.status, headers_seconds=time.monotonic() - started)
                self.send_response(response.status)
                for key, value in response.getheaders():
                    if key.lower() not in {"connection", "transfer-encoding", "content-length"}:
                        self.send_header(key, value)
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                while chunk := response.read1(8192):
                    captured.extend(chunk[:max(0, CAPTURE_BYTES - len(captured))])
                    total += len(chunk)
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (OSError, http.client.HTTPException) as exc:
                record["transport_error"] = type(exc).__name__
                self.close_connection = True
            finally:
                connection.close()
                record.update(elapsed_seconds=time.monotonic() - started,
                              response=captured.decode("utf-8", errors="replace"),
                              response_bytes=total, response_truncated=total > CAPTURE_BYTES)
                with lock:
                    records.append(record)
                    with path.open("a", encoding="utf-8") as stream:
                        stream.write(json.dumps(record, ensure_ascii=False) + "\n")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
    thread = spawn_context_thread(server.serve_forever, name="routed-live-wire")
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1", records
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def _configure(home, proxy_url, plan):
    catalog = home / "legiao/data"
    catalog.mkdir(parents=True)
    _write(catalog / "agents.json", {"schemaVersion": 1, "agents": [{
        "id": "analista_dados", "nome": "Analista de dados", "categoria": "dados",
        "resumo": plan["goal"], "pedido": plan["goal"], "orquestrador": False, "encadeia": []}]})
    _write(catalog / "commands.json", {"schemaVersion": 1, "commands": [{
        "name": "analista_dados", "description": plan["goal"],
        "instructions": TEMPLATE + ". Analyze only granted records using the terminal. Follow the task's output format."}]})
    config = {"updates": {"check": False}, "models_dev": {"url": "http://127.0.0.1:9/api.json"},
              "skills": {"creation_nudge_interval": 0}, "memory": {"nudge_interval": 0},
              "plugins": {"enabled": ["mission_control"], "entries": {"mission_control": {
                  "settings": {"legiao_path": str(catalog.parent)}}}},
              "delegation": {"backend": "nara-measured", "max_iterations": 4,
                  "max_concurrent_children": 1, "oneshot_max_children": 1,
                  "backends": {"nara-measured": {"routes": [{
                      "provider": "custom", "model": MODEL, "base_url": proxy_url,
                      "capabilities": {"supports_tools": True, "supports_reasoning": True,
                                       "supports_vision": False, "context_window": plan["min_worker_context"]}}],
                      "scoped_terminal": {"image": plan["image"], "docker_host": plan["docker_host"]}}}}}
    _write(home / "config.yaml", config)
    (home / "SOUL.md").write_text(HOST_ONLY, encoding="utf-8")


def _office(session_id, mission_id):
    from plugins.mission_control.contracts import Mission, MissionStatus
    from plugins.mission_control.store import MissionStore
    store = MissionStore.open_default()
    store.create(Mission(mission_id=mission_id, objective="Synthetic routed sum", completion_criteria=["record evidence"]))
    store.transition(mission_id, MissionStatus.PLANNED)
    store.transition(mission_id, MissionStatus.RUNNING)
    store.bind_goal(mission_id, {"session_id": session_id})


def _office_state(mission_id):
    from fastapi.testclient import TestClient
    from nara_cli import web_server
    with TestClient(web_server.app) as client:
        client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
        response = client.get("/api/plugins/mission-control/state")
        response.raise_for_status()
        row = next(row for row in response.json()["missions"] if row["mission_id"] == mission_id)
        return {key: row[key] for key in ("tasks", "workers", "status", "verification_counts")}


def run(output):
    plan = json.loads((output / "plan.json").read_text())
    if plan["planned_runtime"]["harness_sha256"] != _identity()["harness_sha256"]:
        raise ValueError("Harness changed after declaration")
    with (output / "started.json").open("x", encoding="utf-8") as started:
        json.dump({"runtime": _identity(), "started_at": time.time()}, started)
    home = output / "profile"
    home.mkdir()
    os.environ.update(NARA_HOME=str(home), HOME=str(home), NARA_SINGLE_QUERY_SESSION="1")
    from evals.mission_gateway_turn_gate.run import _model_server
    from evals.scoped_memory_workers.routed import _remaining
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    from nara_state import SessionDB

    marker = uuid.uuid4().hex
    session_id, mission_id = "routed-live-" + marker, "routed-live-mission-" + marker
    store = TemporalMemoryStore(home / "memories/nara-temporal.db")
    memory_id = store.add(json.dumps(plan["memory_content"]), memory_id="metrics-" + marker,
                         layer="semantic", source_type="fixture", source_ref="routed-live-development",
                         status="active")["memory_id"]
    tasks = [{"goal": plan["goal"], "context": TASK_CONTEXT,
              "execution": "scoped_terminal", "memory_ids": [memory_id]}]
    issued = []

    def leader(body):
        if not isinstance(body.get("messages"), list):
            raise ValueError("Controlled leader supports chat only")
        if issued:
            return {"role": "assistant", "content": "CONTROLLED-LEADER-RECEIVED-RESULT"}
        issued.append(True)
        return {"role": "assistant", "content": "", "tool_calls": [{"id": CALL_ID,
            "type": "function", "function": {"name": "delegate_task", "arguments": json.dumps({"tasks": tasks})}}]}

    report = {"development_only": True, "learning_gain_measured": False,
              "skill_promoted": False, "attempts": 1, "expected_answer": plan["expected_answer"]}
    db, parent = SessionDB(db_path=home / "state.db"), None
    db.ensure_session(session_id, source="cli")
    rows = []
    try:
        with _recording_proxy(output / "wire.jsonl") as (proxy_url, records):
            _configure(home, proxy_url, plan)
            from run_agent import AIAgent
            _office(session_id, mission_id)
            with _model_server(leader) as (leader_url, calls):
                parent = AIAgent(provider="custom", base_url=leader_url, api_key="fixture", model="fixture-leader",
                                 session_db=db, session_id=session_id, platform="cli", max_iterations=4,
                                 enabled_toolsets=["terminal", "delegation"], quiet_mode=True,
                                 prefill_messages=[{"role": "user", "content": PARENT_ONLY}],
                                 skip_background_review=True)
                conversation = parent.run_conversation("Delegate the data task to its specialist.")
                joined = next((json.loads(row["content"]) for row in conversation.get("messages", [])
                               if row.get("role") == "tool" and row.get("tool_call_id") == CALL_ID), {})
                rows = joined.get("results", [])
                count = sum(row["path"] == "/v1/chat/completions" for row in records)
                replay = json.loads(parent._invoke_tool("delegate_task", {"tasks": tasks}, "replay-turn",
                                                       tool_call_id=CALL_ID))
                report.update(first=joined, replay=replay, office=_office_state(mission_id),
                              leader_completed=conversation.get("completed"),
                              leader_chat_requests=sum(isinstance(row.get("messages"), list) for row in calls),
                              new_inference_on_replay=sum(row["path"] == "/v1/chat/completions" for row in records) - count)
            requests = [json.loads(row["request"]) for row in records if row["path"] == "/v1/chat/completions"]
            metadata = [json.loads(row["response"]) for row in records
                        if row["path"] == "/api/show" and row.get("status") == 200 and not row["response_truncated"]]
            observed_contexts = [value for row in metadata for key, value in row.get("model_info", {}).items()
                                 if key.endswith(".context_length") and type(value) is int]
            wire = json.dumps(requests, ensure_ascii=False)
            report.update(child_inference_requests=len(requests),
                          local_model_context_window=max(observed_contexts, default=0),
                          local_metadata_verified=any(row.get("model_info", {}).get("general.architecture")
                                                      and not row.get("remote_model") and not row.get("remote_host") for row in metadata)
                                                  and max(observed_contexts, default=0) >= plan["min_worker_context"],
                          prompt_scope_ok=bool(requests) and TEMPLATE in wire and PARENT_ONLY not in wire and HOST_ONLY not in wire,
                          terminal_only=bool(requests) and all({t["function"]["name"] for t in r.get("tools", [])} == {"terminal"} for r in requests),
                          tool_results=[m for r in requests for m in r.get("messages", []) if m.get("role") == "tool"],
                          tool_calls=[c for r in requests for m in r.get("messages", []) for c in m.get("tool_calls", [])],
                          request_timings=[{"path": r["path"], "seconds": r["elapsed_seconds"], "status": r.get("status")} for r in records])
    except Exception as exc:
        logging.exception("Synthetic routed development evaluation failed")
        report["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if parent is not None:
            parent.close()
        db.close()
        report["remaining_containers"] = _remaining(plan["docker_host"], rows)
    report["answer_verified"] = len(rows) == 1 and rows[0].get("status") == "completed" and rows[0].get("summary", "").strip() == plan["expected_answer"]
    office = report.get("office", {})
    report["office_verified"] = (len(rows) == len(office.get("tasks", [])) == len(office.get("workers", [])) == 1
                                and office["workers"][0]["worker_id"] == rows[0]["worker_id"]
                                and office["workers"][0]["status"] == "released"
                                and office["tasks"][0]["status"] == "done"
                                and office["status"] == "running" and not office["verification_counts"])
    report["fixture_passed"] = bool(report["answer_verified"] and report.get("prompt_scope_ok") and report.get("terminal_only")
                                    and report.get("office_verified") and report.get("local_metadata_verified")
                                    and report.get("new_inference_on_replay") == 0 and report["remaining_containers"] == 0)
    _write(output / "result.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--image")
    parser.add_argument("--docker-host")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    result = run(args.output.resolve()) if args.execute else prepare(args.output.resolve(), args.image, args.docker_host)
    print(json.dumps(result, ensure_ascii=False, indent=2))
