"""The Office detail door exposes only bounded task evidence from canonical stores."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import json
import sqlite3

from fastapi.testclient import TestClient

from nara_cli import web_server
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import Artifact, Mission, MissionStatus, Receipt
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.store import MissionStore
from plugins.mission_control.workers import WorkerLeaseService


def test_worker_detail_shows_only_proven_context_fingerprint(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(tmp_path))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(Mission(mission_id="context-proof", objective="Work", completion_criteria=["done"]))
    store.transition("context-proof", MissionStatus.PLANNED)
    store.transition("context-proof", MissionStatus.RUNNING)
    store.request_task("context-proof", "request", {"board": "default", "idempotency_key": "mission:context"})
    store.link_task("context-proof", "request", "task-one", "running")
    grant = {"source": "kanban-policy-v1", "sha256": "c" * 64, "size_bytes": 381}
    store.admit_kanban_run(board="default", task_id="task-one", profile="worker-a", run_id=7,
                           claim_lock="private-lock", creation_key="mission:context", context_grant=grant)
    WorkerLeaseService(store).claim("context-proof", "task-one", "worker-a",
                                    lease_id="kanban:task-one:7")
    board = tmp_path / "kanban.db"
    with sqlite3.connect(board) as db:
        db.execute("CREATE TABLE task_runs (id INTEGER, task_id TEXT, profile TEXT)")
        db.execute("CREATE TABLE task_events (task_id TEXT, run_id INTEGER, kind TEXT, payload TEXT)")
        db.execute("INSERT INTO task_runs VALUES (7, 'task-one', 'worker-a')")
        marker = {"session_id": "session-a", "request_id": 'kanban:["default","task-one",7]'}
        db.execute("INSERT INTO task_events VALUES (?, ?, ?, ?)",
                   ("task-one", 7, "owner_admitted", json.dumps(marker)))
    client = TestClient(web_server.app, raise_server_exceptions=False)
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    endpoint = "/api/plugins/mission-control/missions/context-proof/workers/kanban:task-one:7"

    response = client.get(endpoint)
    assert response.status_code == 200, response.text
    assert response.json()["task"]["context_grant"] == grant
    assert "private-lock" not in response.text

    with sqlite3.connect(board) as db:
        db.execute("DELETE FROM task_events")
    assert client.get(endpoint).json()["task"]["context_grant"] is None


def test_worker_detail_is_authenticated_scoped_to_lease_and_redacts_payloads(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    store = MissionStore(tmp_path / "missions.db")
    ledger = ExperienceLedger(tmp_path / "ledger.db")
    artifact_store = ArtifactStore(store, tmp_path / "artifacts")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr(ExperienceLedger, "open_default", classmethod(lambda cls: ledger))
    monkeypatch.setattr(ArtifactStore, "open_default", classmethod(lambda cls: artifact_store))
    store.create(Mission(mission_id="detail-proof", objective="Inspect task", completion_criteria=["done"],
                         constraints={"secret": "private-constraint"}))
    store.request_task("detail-proof", "request", {"title": "task", "secret": "private-context"})
    store.link_task("detail-proof", "request", "task-one", "active")
    store.transition("detail-proof", MissionStatus.PLANNED)
    store.transition("detail-proof", MissionStatus.RUNNING)
    leases = WorkerLeaseService(store)
    start = datetime.now(UTC) - timedelta(seconds=20)
    leases.claim("detail-proof", "task-one", "old-worker", lease_id="old-lease", ttl_seconds=3, now=start)
    leases.claim("detail-proof", "task-one", "new-worker", lease_id="new-lease", ttl_seconds=300,
                 model="model-x", provider="ollama", now=datetime.now(UTC))
    artifact = artifact_store.put_bytes("detail-proof", b"verified artifact content", producer_id="old-worker",
                                        media_type="text/plain", metadata={"secret": "private-artifact"})
    store.prepare_receipt(Receipt(receipt_id="receipt-one", mission_id="detail-proof", task_id="task-one",
                                  intention="private-intention", agent_id="old-worker", tool="terminal",
                                  target="private-target", idempotency_key="receipt-key",
                                  observed_result={"secret": "private-result"}, artifact_ids=[artifact.artifact_id]))
    store.register_artifact(Artifact(artifact_id="artifact-unlinked", sha256="a" * 64,
                                     media_type="text/plain", size_bytes=15,
                                     producer_id="old-worker", mission_id="detail-proof",
                                     location="/private/artifact", metadata={"secret": "private-unlinked"}))
    ledger.record(kind="tool.completed", event_id="unsafe-tool", mission_id="detail-proof",
                  task_id="task-one", turn_id="private-turn", tool="terminal?secret=private-tool", status="ok",
                  payload={"secret": "private-ledger", "artifact_ids": [artifact.artifact_id, "unlinked"]})
    ledger.record(kind="llm.completed", mission_id="detail-proof", task_id="task-one",
                  input_tokens=10, output_tokens=5, cost_usd=.01, payload={"secret": "private-usage"})
    ledger.record(kind="llm.completed", mission_id="detail-proof", task_id="task-one",
                  input_tokens=7, output_tokens=3, cost_usd=None)
    client = TestClient(web_server.app, raise_server_exceptions=False)
    endpoint = "/api/plugins/mission-control/missions/detail-proof/workers/new-lease"
    assert client.get(endpoint).status_code == 401
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    response = client.get(endpoint)
    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["evidence_scope"] == "task"
    assert detail["worker_evidence"] is None  # legacy task row has no frozen board/run admission
    assert detail["task"]["context_grant"] is None
    assert detail["lease"]["worker_id"] == "new-worker"
    assert detail["lease"]["heartbeat_at"] and detail["lease"]["expires_at"]
    assert detail["usage"] == {"llm_calls": 2, "input_tokens": 17, "output_tokens": 8,
                               "cost_usd": None, "cost_known_usd": .01, "unknown_cost_calls": 1}
    assert detail["activity"][0]["tool"] == "tool"
    assert detail["activity"][0]["turn_id"] == hashlib.sha256(b"private-turn").hexdigest()[:16]
    assert detail["activity"][0]["artifact_ids"] == [detail["artifacts"][0]["id"]]
    assert detail["receipt_count"] == 1 and detail["artifact_count"] == 1
    assert detail["receipts"][0]["id"] != "receipt-one"
    assert detail["artifacts"][0]["id"] != artifact.artifact_id
    assert detail["artifacts"][0]["preview_id"] == artifact.artifact_id
    preview_url = endpoint + "/artifacts/" + artifact.artifact_id
    preview = client.get(preview_url)
    assert preview.status_code == 200 and preview.json()["content"] == "verified artifact content"
    assert preview.headers["Cache-Control"] == "no-store"
    assert client.get(endpoint + "/artifacts/artifact-unlinked").status_code == 404
    assert client.get(endpoint.replace("new-lease", "old-lease")).json()["lease"]["presence"] == "offline"
    assert client.get(endpoint.replace("new-lease", "not-a-lease")).status_code == 404
    for secret in ("private-constraint", "private-context", "private-intention", "private-target",
                   "private-result", "private-artifact", "private-unlinked", "private-ledger", "private-tool", "private-usage"):
        assert secret not in response.text
    content_path = artifact_store.root / artifact.sha256[:2] / artifact.sha256
    content_path.write_bytes(b"x" * 65_537)
    assert client.get(preview_url).status_code == 409
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"verified artifact content")
    content_path.unlink()
    content_path.symlink_to(outside)
    assert client.get(preview_url).status_code == 409


def test_task_usage_treats_invalid_costs_as_unknown(tmp_path):
    ledger = ExperienceLedger(tmp_path / "ledger.db")
    for value in (.25, float("inf"), -.1):
        ledger.record(kind="llm.completed", mission_id="mission", task_id="task", cost_usd=value)

    usage = ledger.office_task_evidence("mission", "task")["usage"]
    assert usage["llm_calls"] == 3
    assert usage["cost_usd"] is None
    assert usage["cost_known_usd"] == .25
    assert usage["unknown_cost_calls"] == 2


def test_worker_detail_counts_only_persisted_office_actions_at_mission_scope(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(Mission(mission_id="office-actions", objective="Inspect interventions",
                         completion_criteria=["done"]))
    store.request_task("office-actions", "request", {"title": "task"})
    store.link_task("office-actions", "request", "task-one", "active")
    WorkerLeaseService(store).claim("office-actions", "task-one", "worker-one", lease_id="lease-one")
    planned = store.transition("office-actions", MissionStatus.PLANNED, actor_id="user")
    client = TestClient(web_server.app, raise_server_exceptions=False)
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    detail_url = "/api/plugins/mission-control/missions/office-actions/workers/lease-one"
    assert client.get(detail_url).json()["mission"]["office_action_count"] == 0

    action = {"action": "resume", "expected_version": planned.version, "request_id": "resume-one"}
    action_url = "/api/plugins/mission-control/missions/office-actions/actions"
    assert client.post(action_url, json=action).status_code == 200
    assert client.post(action_url, json=action).status_code == 200
    detail = client.get(detail_url).json()
    assert detail["mission"]["office_action_count"] == 1
    assert detail["evidence_scope"] == "task"
    assert detail["lease"]["worker_id"] == "worker-one"
    assert [event.payload["reason"] for event in store.events("office-actions")
            if event.actor_id == "nara-office-user"] == ["nara-office:resume"]
