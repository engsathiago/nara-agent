"""Office writes through the real authenticated plugin API and one MissionStore."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from nara_cli import web_server
from plugins.mission_control.contracts import EffectStatus, Mission, MissionStatus, Receipt
from plugins.mission_control.store import MissionStore
from plugins.mission_control.workers import WorkerLeaseService
from plugins.mission_control.effect_hooks import pre_tool_call, post_tool_call


BASE = "/api/plugins/mission-control/missions/office-owned/actions"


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
    assert all(event["worker_id"] == "worker-real" for event in activity)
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
