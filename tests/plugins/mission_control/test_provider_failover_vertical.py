"""A failed HTTP provider falls back within one mission turn and preserves its artifact."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
from pathlib import Path
from threading import Thread
import tempfile

import pytest

from evals.mission_gateway_turn_gate.run import _model_server
from evals.provider_failover_mission import run as cloud_probe
from nara_cli import lifecycle, plugins
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import Mission
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService
from run_agent import AIAgent


@contextmanager
def _rejected_provider():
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


def _tool(body, name, arguments):
    available = {row["function"]["name"] for row in body.get("tools") or []}
    if name not in available and "tool_call" in available:
        name, arguments = "tool_call", {"calls": [{"name": name, "arguments": arguments}]}
    assert name in available
    return {"role": "assistant", "content": None, "tool_calls": [{
        "id": f"route-{len(body['messages'])}", "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }]}


@pytest.mark.parametrize("secondary_model", ["secondary-route", "gpt-oss:120b-cloud"])
def test_failed_primary_and_secondary_http_route_finish_one_mission(tmp_path, monkeypatch, secondary_model):
    home = tmp_path / "profile"
    home.mkdir()
    monkeypatch.setenv("NARA_HOME", str(home))
    (home / "config.yaml").write_text(
        "model:\n  provider: custom\n  default: primary-route\n  streaming: false\n")
    plugins.discover_plugins(force=True)
    assert lifecycle.has_hook("model_fallback_activated")

    session, task, mission_id = "route-session", "route-task", "route-mission"
    missions = MissionStore.open_default()
    missions.create(Mission(mission_id=mission_id, objective="Deliver a verified file",
                            completion_criteria=["file verified"], session_id=session))
    missions.transition(mission_id, "planned")
    missions.transition(mission_id, "running")
    missions.request_task(mission_id, "deliver", {"title": "Deliver file"})
    missions.link_task(mission_id, "deliver", task, "running")
    target = home / "delivery.txt"
    expected = b"Fallback route completed.\n"

    def reply(body):
        messages = body.get("messages") or []
        last_user = max(index for index, row in enumerate(messages) if row["role"] == "user")
        results = [row for row in messages[last_user + 1:] if row["role"] == "tool"]
        if not results:
            return _tool(body, "write_file", {"path": str(target), "content": expected.decode()})
        if len(results) == 1:
            return _tool(body, "read_file", {"path": str(target)})
        return {"role": "assistant", "content": "File delivered and read back."}

    with _rejected_provider() as (primary, rejected), _model_server(reply) as (secondary, served):
        agent = AIAgent(provider="custom", api_key="local", base_url=primary,
                        model="primary-route", fallback_model=[{"provider": "custom",
                        "model": secondary_model, "base_url": secondary, "api_key": "local"}],
                        session_id=session, cwd=str(tmp_path), platform="cli", quiet_mode=True,
                        enabled_toolsets=["file"], max_iterations=5, max_tokens=300,
                        skip_context_files=True, skip_memory=True,
                        skip_background_review=True, save_trajectories=False)
        assert agent._disable_streaming_seed is True
        answer = agent.run_conversation("Write the requested file and read it back.", task_id=task)

    assert answer["completed"] is True and answer["failed"] is False
    assert [path for path in rejected if path.endswith("/chat/completions")] == ["/v1/chat/completions"]
    served_turns = [row for row in served if "messages" in row]
    assert len(served_turns) == 3 and all(row["model"] == secondary_model for row in served_turns)
    assert all(not row.get("stream") for row in served_turns)
    assert target.read_bytes() == expected
    events = ExperienceLedger.open_default().events(mission_id)
    switches = [row for row in events if row["kind"] == "llm.route.changed"]
    assert len(switches) == 1
    switch = switches[0]
    assert switch["task_id"] == task and switch["turn_id"]
    assert switch["payload"]["reason"] == "auth"
    assert switch["payload"]["from_model"] == "primary-route"
    assert switch["payload"]["to_model"] == secondary_model
    assert "credential rejected" not in str(switch)
    assert len([row for row in events if row["kind"] == "llm.completed"
                and row["model"] == secondary_model]) == 3

    mission = MissionStore.open_default().get(mission_id)
    writes = [row for row in mission.receipts.values() if row["tool"] == "write_file"]
    assert len(writes) == 1 and writes[0]["effect_status"] == "confirmed"
    artifacts = ArtifactStore.open_default()
    artifact = artifacts.put_bytes(mission_id, target.read_bytes(), producer_id=session,
                                   metadata={"receipt_id": writes[0]["receipt_id"]})
    proof = VerificationService(missions, artifacts).verify_artifact(
        mission_id, "file verified", artifact.artifact_id,
        verifier_id="independent-file-check", executor_id=session)
    assert proof.status.value == "pass"
    missions.transition(mission_id, "verifying")
    missions.transition(mission_id, "completed")
    assert hashlib.sha256(target.read_bytes()).hexdigest() == artifact.artifact_id.split(":", 1)[1]
    assert MissionStore.open_default().verify_projection(mission_id)


def test_opt_in_runner_with_scripted_http_transport(monkeypatch):
    temp_root = "/tmp" if Path("/tmp").is_dir() else None
    with tempfile.TemporaryDirectory(prefix="nara-provider-scripted-", dir=temp_root) as directory:
        home = Path(directory)
        target = home / "delivery.txt"

        def reply(body):
            messages = body.get("messages") or []
            last_user = max(index for index, row in enumerate(messages) if row["role"] == "user")
            results = [row for row in messages[last_user + 1:] if row["role"] == "tool"]
            if not results:
                return _tool(body, "write_file", {"path": str(target),
                                                  "content": cloud_probe.CONTENT.decode()})
            if len(results) == 1:
                return _tool(body, "read_file", {"path": str(target)})
            return {"role": "assistant", "content": "File delivered and read back."}

        with _model_server(reply) as (secondary, served):
            class ScriptedMeter(cloud_probe.Meter):
                def __init__(self):
                    super().__init__(upstream=secondary.removesuffix("/v1"))

            monkeypatch.setattr(cloud_probe, "Meter", ScriptedMeter)
            report = cloud_probe.run(home)

        assert report["status"] == "passed", report
        assert report["primary_http_requests"] == 1
        assert report["grade"]["projection_consistent"]
        assert len(report["calls"]) == 3 and report["denied"] == 0
        assert all(row["model"] == cloud_probe.MODEL and not row.get("stream")
                   for row in served if "messages" in row)
