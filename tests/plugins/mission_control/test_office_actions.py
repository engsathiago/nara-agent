"""Office writes through the real authenticated plugin API and one MissionStore."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from nara_cli import web_server
from nara_cli import kanban_db, kanban_db_connect
from plugins.mission_control.contracts import EffectStatus, Mission, MissionStatus, Receipt
from plugins.mission_control.store import MissionStore
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.supervisor import MissionSupervisor
from plugins.mission_control.workers import WorkerLeaseService
from plugins.mission_control.effect_hooks import pre_tool_call, post_tool_call


BASE = "/api/plugins/mission-control/missions/office-owned/actions"


def test_office_reassigns_only_a_linked_unclaimed_task_on_its_frozen_board(tmp_path, monkeypatch):
    root = tmp_path / ".nara"
    root.mkdir()
    (root / "config.yaml").write_text("{}\n")
    for name in ("writer", "reviewer"):
        profile_dir = root / "profiles" / name
        profile_dir.mkdir(parents=True)
        (profile_dir / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("NARA_HOME", str(root))
    monkeypatch.setenv("NARA_KANBAN_BOARD", "default")
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    kanban_db.create_board("mission-board")
    with kanban_db_connect.connect_closing(board="mission-board") as conn:
        task_id = kanban_db.create_task(conn, title="Write report", assignee="writer",
                                         board="mission-board")
        claimed_id = kanban_db.create_task(conn, title="Already running", assignee="writer",
                                           board="mission-board")
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(Mission(mission_id="office-owned", objective="Report",
                         completion_criteria=["reviewed"]))
    store.request_task("office-owned", "report", {"title": "Write report", "board": "mission-board"})
    store.link_task("office-owned", "report", task_id, "todo")
    store.request_task("office-owned", "running", {"title": "Already running", "board": "mission-board"})
    store.link_task("office-owned", "running", claimed_id, "active")
    store.transition("office-owned", MissionStatus.PLANNED)
    with kanban_db_connect.connect_closing(board="mission-board") as conn:
        assert kanban_db.claim_task(conn, claimed_id) is not None
    url = f"/api/plugins/mission-control/missions/office-owned/tasks/{task_id}/reassign"
    client = TestClient(web_server.app, raise_server_exceptions=False)
    payload = {"profile": "reviewer", "expected_assignee": "writer"}
    assert client.post(url, json=payload).status_code == 401
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    state = client.get("/api/plugins/mission-control/state").json()
    assignment = next(task["assignment"] for task in state["missions"][0]["tasks"]
                      if task["task_id"] == task_id)
    assert assignment == {"status": "ready", "assignee": "writer", "reassignable": True}
    assert "reviewer" in state["operator_profiles"]
    assert client.post(url.replace(task_id, "other-task"), json=payload).status_code == 404
    assert client.post(url.replace(task_id, claimed_id), json=payload).status_code == 409
    assert client.post(url, json={**payload, "profile": "missing"}).status_code == 400
    result = client.post(url, json=payload)
    assert result.status_code == 200, result.text
    assert result.json()["assignment"]["assignee"] == "reviewer"
    with kanban_db_connect.connect_closing(board="mission-board") as conn:
        assert kanban_db.get_task(conn, task_id).assignee == "reviewer"
    assert client.post(url, json=payload).status_code == 409
    tasks = client.get("/api/plugins/mission-control/state").json()["missions"][0]["tasks"]
    assert next(task["assignment"]["assignee"] for task in tasks if task["task_id"] == task_id) == "reviewer"


def test_office_activity_is_authenticated_bounded_and_excludes_tool_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(Mission(mission_id="office-owned", objective="Inspect activity",
                         completion_criteria=["visible"]))
    store.request_task("office-owned", "request", {"title": "real task"})
    store.link_task("office-owned", "request", "task-real", "active")
    WorkerLeaseService(store).claim("office-owned", "task-real", "worker-real")
    pre_tool_call(tool_name="terminal", args={"command": "secret-token"}, task_id="task-real",
                  session_id="session-secret", tool_call_id="call-real")
    post_tool_call(tool_name="terminal", result="secret-token", task_id="task-real",
                   session_id="session-secret", tool_call_id="call-real", status="ok", duration_ms=12)

    client = TestClient(web_server.app, raise_server_exceptions=False)
    url = "/api/plugins/mission-control/state"
    assert client.get(url).status_code == 401
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    response = client.get(url)
    assert response.status_code == 200, response.text
    activity = response.json()["activity"]
    assert {event["kind"] for event in activity} == {"tool.completed", "tool.started"}
    assert all(event["worker_id"] is None for event in activity)
    assert all(event["tool"] == "terminal" and event["task_id"] == "task-real" for event in activity)
    assert all(set(event) == {"event_id", "mission_id", "task_id", "worker_id", "kind",
                              "status", "tool", "duration_ms", "occurred_at"} for event in activity)
    assert "secret-token" not in response.text
    assert "session-secret" not in response.text


def test_office_resume_cancel_are_versioned_and_replay_safe(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    created = store.create(Mission(mission_id="office-owned", objective="Run one mission",
                                   completion_criteria=["verified"]))
    planned = store.transition(created.mission_id, MissionStatus.PLANNED)
    client = TestClient(web_server.app, raise_server_exceptions=False)
    unauthenticated = client.post(BASE, json={
        "action": "resume", "expected_version": planned.version, "request_id": "resume-001"})
    assert unauthenticated.status_code == 401
    assert store.get(created.mission_id).status is MissionStatus.PLANNED
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN

    resume = {"action": "resume", "expected_version": planned.version, "request_id": "resume-001"}
    first = client.post(BASE, json=resume)
    assert first.status_code == 200, first.text
    assert first.json()["mission"]["status"] == "running"
    after_resume = store.get(created.mission_id)
    assert after_resume.status is MissionStatus.RUNNING
    assert store.verify_projection(created.mission_id)

    replay = client.post(BASE, json=resume)
    assert replay.status_code == 200, replay.text
    assert replay.json()["event_count"] == first.json()["event_count"]

    stale_cancel = client.post(BASE, json={
        "action": "cancel", "expected_version": planned.version, "request_id": "cancel-stale"})
    assert stale_cancel.status_code == 409
    assert store.get(created.mission_id).status is MissionStatus.RUNNING
    cancel = {"action": "cancel", "expected_version": after_resume.version,
              "request_id": "cancel-001"}
    result = client.post(BASE, json=cancel)
    assert result.status_code == 200, result.text
    assert result.json()["mission"]["status"] == "cancelled"
    assert store.get(created.mission_id).status is MissionStatus.CANCELLED
    assert client.post(BASE, json=cancel).json()["event_count"] == result.json()["event_count"]
    assert store.verify_projection(created.mission_id)

def test_office_pause_stops_new_work_and_requires_explicit_resume(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(Mission(mission_id="office-owned", objective="Pause one mission",
                         completion_criteria=["verified"]))
    store.transition("office-owned", MissionStatus.PLANNED)
    running = store.transition("office-owned", MissionStatus.RUNNING)
    client = TestClient(web_server.app, raise_server_exceptions=False)
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN

    request = {"action": "pause", "expected_version": running.version, "request_id": "pause-001"}
    paused = client.post(BASE, json=request)
    assert paused.status_code == 200, paused.text
    assert paused.json()["mission"]["status"] == "paused"
    assert client.post(BASE, json=request).json()["event_count"] == paused.json()["event_count"]
    assert client.post(BASE, json={"action": "resume", "expected_version": running.version,
                                   "request_id": "resume-stale"}).status_code == 409
    current = store.get("office-owned")
    assert current.status is MissionStatus.PAUSED
    assert store.verify_projection("office-owned")

    resumed = client.post(BASE, json={"action": "resume", "expected_version": current.version,
                                      "request_id": "resume-002"})
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["mission"]["status"] == "running"


def test_office_rejects_pause_for_nonresumable_study_job(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(Mission(mission_id="office-owned", objective="Study", completion_criteria=["verified"],
                         constraints={"study_job": True}))
    running = store.transition("office-owned", MissionStatus.PLANNED)
    client = TestClient(web_server.app, raise_server_exceptions=False)
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN

    response = client.post(BASE, json={"action": "pause", "expected_version": running.version,
                                       "request_id": "pause-study-001"})

    assert response.status_code == 409
    assert "no resumable pause checkpoint" in response.json()["detail"]
    assert store.get("office-owned").status is MissionStatus.PLANNED
    assert store.verify_projection("office-owned")


def test_office_does_not_resume_unreconciled_mission(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(Mission(mission_id="office-owned", objective="Needs user",
                         completion_criteria=["verified"]))
    store.transition("office-owned", MissionStatus.PLANNED)
    waiting = store.transition("office-owned", MissionStatus.NEEDS_INPUT)
    client = TestClient(web_server.app, raise_server_exceptions=False)
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN

    refused = client.post(BASE, json={
        "action": "resume", "expected_version": waiting.version, "request_id": "resume-002"})
    assert refused.status_code == 409
    assert store.get("office-owned").status is MissionStatus.NEEDS_INPUT
    assert len(store.events("office-owned")) == 3


def test_cancel_preserves_unknown_effect_and_stale_click_cannot_erase_it(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(Mission(mission_id="office-owned", objective="Inspect external effect",
                         completion_criteria=["effect reconciled"]))
    store.transition("office-owned", MissionStatus.PLANNED)
    old = store.transition("office-owned", MissionStatus.RUNNING)
    receipt = Receipt(receipt_id="effect-1", mission_id="office-owned", task_id="task-1",
                      intention="one remote write", agent_id="worker-1", tool="terminal",
                      target="owned-fixture", idempotency_key="write-1")
    store.prepare_receipt(receipt)
    uncertain = store.settle_receipt(replace(receipt, effect_status=EffectStatus.UNKNOWN),
                                     idempotency_key="settle-unknown")
    client = TestClient(web_server.app, raise_server_exceptions=False)
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN

    stale = client.post(BASE, json={
        "action": "cancel", "expected_version": old.version, "request_id": "cancel-old"})
    assert stale.status_code == 409
    assert store.get("office-owned").receipts["effect-1"]["effect_status"] == "unknown"
    assert len(store.events("office-owned")) == 5

    cancelled = client.post(BASE, json={
        "action": "cancel", "expected_version": uncertain.version, "request_id": "cancel-unknown"})
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["mission"]["unresolved_effect_count"] == 1
    assert cancelled.json()["mission"]["receipt_counts"]["unknown"] == 1
    assert "require reconciliation" in cancelled.json()["effect_warning"]
    mission = store.get("office-owned")
    assert mission.status is MissionStatus.CANCELLED
    assert mission.receipts["effect-1"]["effect_status"] == "unknown"
    assert [event.event_type for event in store.events("office-owned")][-1] == "mission.status_changed"
    assert sum(event.event_type == "mission.receipt_prepared" for event in store.events("office-owned")) == 1
    assert sum(event.event_type == "mission.receipt_settled" for event in store.events("office-owned")) == 1
    assert store.verify_projection("office-owned")


def test_office_recovers_after_observing_every_restart_effect(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(Mission(mission_id="office-owned", objective="Recover writes",
                         completion_criteria=["writes reconciled"]))
    store.transition("office-owned", MissionStatus.PLANNED)
    store.transition("office-owned", MissionStatus.RUNNING)
    receipts = ReceiptStore(store)
    for receipt_id in ("effect-a", "effect-b"):
        receipts.prepare(Receipt(receipt_id=receipt_id, mission_id="office-owned", task_id="task-1",
                                 intention="write once", agent_id="worker-1", tool="terminal",
                                 target="destination-record", idempotency_key=f"write:{receipt_id}"))
    receipts.settle("office-owned", "effect-a", "unknown", idempotency_key="lost-confirmation")
    assert MissionSupervisor(store).flag_preexisting_effects(
        started_at=datetime.now(UTC) + timedelta(seconds=10)) == ["office-owned"]

    client = TestClient(web_server.app, raise_server_exceptions=False)
    state_url = "/api/plugins/mission-control/state"
    reconcile_url = "/api/plugins/mission-control/missions/office-owned/receipts"
    initial_version = store.get("office-owned").version
    base = {"status": "confirmed", "expected_version": initial_version,
            "request_id": "reconcile-a", "observation_method": "destination query",
            "evidence_reference": "record-123", "observation": "record exists once"}
    assert client.post(f"{reconcile_url}/effect-a/reconcile", json=base).status_code == 401
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    state = client.get(state_url).json()["missions"][0]
    assert state["status"] == "needs_input"
    assert {effect["receipt_id"] for effect in state["unresolved_effects"]} == {"effect-a", "effect-b"}
    assert all(effect["target"] == "destination-record" for effect in state["unresolved_effects"])
    assert client.post(BASE, json={"action": "resume", "expected_version": initial_version,
                                   "request_id": "resume-early"}).status_code == 409
    assert client.post(f"{reconcile_url}/effect-a/reconcile",
                       json={**base, "evidence_reference": " "}).status_code == 422
    first = client.post(f"{reconcile_url}/effect-a/reconcile", json=base)
    assert first.status_code == 200, first.text
    assert first.json()["receipt"]["observed_result"] == {
        "observation": "record exists once", "evidence_reference": "record-123"}
    assert first.json()["receipt"]["verification_method"] == "office manual: destination query"
    assert client.post(f"{reconcile_url}/effect-a/reconcile", json=base).json()["event_count"] == first.json()["event_count"]
    assert client.post(BASE, json={"action": "resume", "expected_version": first.json()["mission"]["version"],
                                   "request_id": "resume-one-left"}).status_code == 409
    stale = client.post(f"{reconcile_url}/effect-b/reconcile", json={
        **base, "status": "failed", "request_id": "reconcile-b", "expected_version": initial_version})
    assert stale.status_code == 409
    second = client.post(f"{reconcile_url}/effect-b/reconcile", json={
        **base, "status": "failed", "request_id": "reconcile-b", "expected_version": first.json()["mission"]["version"],
        "evidence_reference": "query-456", "observation": "record absent"})
    assert second.status_code == 200, second.text
    assert second.json()["mission"]["unresolved_effect_count"] == 0
    resume = {"action": "resume", "expected_version": second.json()["mission"]["version"],
              "request_id": "resume-after-reconciliation"}
    resumed = client.post(BASE, json=resume)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["mission"]["status"] == "running"
    assert client.post(BASE, json=resume).json()["event_count"] == resumed.json()["event_count"]
    assert store.verify_projection("office-owned")
    assert sum(event.event_type == "mission.receipt_prepared" for event in store.events("office-owned")) == 2
    assert sum(event.event_type == "mission.receipt_settled" for event in store.events("office-owned")) == 3
    assert sum(event.event_type == "mission.receipt_settled" and event.actor_id == "nara-office-user"
               for event in store.events("office-owned")) == 2


def test_office_requires_evidence_even_if_receipt_was_settled_elsewhere(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(Mission(mission_id="office-owned", objective="Recover write",
                         completion_criteria=["write reconciled"]))
    store.transition("office-owned", MissionStatus.PLANNED)
    receipts = ReceiptStore(store)
    receipts.prepare(Receipt(receipt_id="effect-a", mission_id="office-owned", task_id="task-1",
                             intention="write once", agent_id="worker-1", tool="terminal",
                             target="destination-record", idempotency_key="write:a"))
    MissionSupervisor(store).flag_preexisting_effects(started_at=datetime.now(UTC) + timedelta(seconds=10))
    receipts.settle("office-owned", "effect-a", "confirmed", idempotency_key="bare-settlement")
    client = TestClient(web_server.app, raise_server_exceptions=False)
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    result = client.post(BASE, json={"action": "resume", "expected_version": store.get("office-owned").version,
                                     "request_id": "resume-without-evidence"})
    assert result.status_code == 409
    assert store.get("office-owned").status is MissionStatus.NEEDS_INPUT
