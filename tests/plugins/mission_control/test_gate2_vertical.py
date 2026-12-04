"""Gate 2: production hooks and the Office see the same durable mission facts."""

from __future__ import annotations

import argparse
import json

from fastapi.testclient import TestClient

from nara_cli import web_server
from plugins.mission_control import effect_hooks
from plugins.mission_control.cli import register_cli
from plugins.mission_control.contracts import Mission, MissionStatus
from plugins.mission_control.ledger import ExperienceLedger, record_api_retry, record_llm_call
from plugins.mission_control.store import MissionStore
from plugins.mission_control.workers import WorkerLeaseService


def test_gate2_durable_observability_from_runtime_to_office(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    store = MissionStore.open_default()
    store.create(Mission(mission_id="gate-two", objective="Produce an observable artifact",
                         completion_criteria=["artifact verified"]))
    store.request_task("gate-two", "request", {"title": "Produce artifact"})
    store.link_task("gate-two", "request", "task-one", "active")
    store.transition("gate-two", MissionStatus.PLANNED)
    WorkerLeaseService(store).claim("gate-two", "task-one", "worker-one", lease_id="lease-one")
    current_version = store.get("gate-two").version

    client = TestClient(web_server.app, raise_server_exceptions=False)
    detail_url = "/api/plugins/mission-control/missions/gate-two/workers/lease-one"
    assert client.get(detail_url).status_code == 401
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    action = client.post("/api/plugins/mission-control/missions/gate-two/actions", json={
        "action": "resume", "expected_version": current_version, "request_id": "gate-two-resume",
    })
    assert action.status_code == 200, action.text

    record_api_retry(session_id="session-one", task_id="task-one", turn_id="turn-one",
                     api_request_id="turn-one:api:1", retry_count=1, model="model-one")
    record_llm_call(session_id="session-one", task_id="task-one", turn_id="turn-one",
                    api_request_id="turn-one:api:1", model="model-one", provider="ollama", api_duration=.012,
                    usage={"input_tokens": 10, "output_tokens": 5}, cost_usd=.02)
    record_llm_call(session_id="session-one", task_id="task-one", turn_id="turn-two",
                    api_request_id="turn-two:api:1", model="model-one", provider="ollama", api_duration=.013,
                    usage={"input_tokens": 8, "output_tokens": 4}, cost_usd=None)

    for call_id, turn_id, status, result in (
        ("call-failed", "turn-one", "failed", "failed output"),
        ("call-succeeded", "turn-two", "ok", "A" * 17_000),
    ):
        payload = {"tool_name": "terminal", "args": {"command": "run report"},
                   "task_id": "task-one", "session_id": "session-one",
                   "tool_call_id": call_id, "turn_id": turn_id}
        effect_hooks.pre_tool_call(**payload)
        effect_hooks.post_tool_call(**{key: value for key, value in payload.items() if key != "args"},
                                    result=result, status=status, duration_ms=9)

    # Reopen from disk, then enter the authenticated Office API as the consumer.
    ledger = ExperienceLedger.open_default()
    mission = MissionStore.open_default().get("gate-two")
    assert mission is not None and len(mission.receipts) == 2
    assert len(mission.artifacts) == 1
    detail_response = client.get(detail_url)
    assert detail_response.status_code == 200, detail_response.text
    detail = detail_response.json()
    assert detail["api_retry_attempts"] == 1
    assert detail["mission"]["office_action_count"] == 1
    assert detail["usage"] == {"llm_calls": 2, "input_tokens": 18, "output_tokens": 9,
                               "cost_usd": None, "cost_known_usd": .02,
                               "unknown_cost_calls": 1}
    assert detail["receipt_count"] == 2 and detail["artifact_count"] == 1
    assert {row["effect_status"] for row in detail["receipts"]} == {"confirmed", "failed"}
    assert len({row["turn_id"] for row in detail["activity"]}) == 2
    assert {row["kind"] for row in detail["activity"]} == {"tool.started", "tool.completed"}
    artifact_id = detail["artifacts"][0]["id"]
    assert any(artifact_id in row["artifact_ids"] for row in detail["activity"])
    office = client.get("/api/plugins/mission-control/state")
    assert office.status_code == 200, office.text
    assert office.json()["tool_failures"]["count"] == 1

    parser = argparse.ArgumentParser()
    register_cli(parser)
    tree_args = parser.parse_args(["ledger", "gate-two"])
    assert tree_args.func(tree_args) == 0
    tree = json.loads(capsys.readouterr().out)
    assert tree["tasks"][0]["agents"] == ["session-one"]
    assert set(tree["tasks"][0]["turns"]) == {"turn-one", "turn-two"}
    assert len(tree["artifacts"]) == 1
    assert tree["totals"]["errors"] == 1
    assert tree["totals"]["cost_usd"] is None
    assert tree["totals"]["cost_known_usd"] == .02
    assert tree["totals"]["unknown_cost_calls"] == 1

    retention_args = parser.parse_args(["ledger-retention"])
    assert retention_args.func(retention_args) == 0
    retention = json.loads(capsys.readouterr().out)
    assert retention["policy"] == "preserve_originals"
    assert retention["event_count"] == len(ledger.events("gate-two"))
    assert retention["database_bytes"] > 0
