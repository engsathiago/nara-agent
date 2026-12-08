"""Authenticated Office messages reach one admitted Kanban run through the real comment store."""

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from nara_cli import kanban_db as kb, web_server
from nara_cli.kanban_db_connect import connect_closing
from plugins.mission_control.contracts import Mission
from plugins.mission_control.store import MissionStore
from plugins.mission_control.workers import WorkerLeaseService
from tools import kanban_tools


def test_office_message_reaches_only_current_worker_run(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(tmp_path))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    board = "office-chat"
    kb.create_board(board)
    with connect_closing(board=board) as conn:
        task_id = kb.create_task(conn, title="Write report", assignee="worker-a",
                                 board=board, idempotency_key="mission:report")
        kb.recompute_ready(conn)
        task = kb.claim_task(conn, task_id)
        marker = {"session_id": "worker-session", "request_id":
                  "kanban:" + json.dumps([board, task_id, task.current_run_id], separators=(",", ":"))}
        with kb.write_txn(conn):
            kb._append_event(conn, task_id, "owner_admitted", marker, run_id=task.current_run_id)
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(Mission(mission_id="mission-chat", objective="Report", completion_criteria=["verified"]))
    store.transition("mission-chat", "planned")
    store.transition("mission-chat", "running")
    store.request_task("mission-chat", "request", {"board": board, "idempotency_key": "mission:report"})
    store.link_task("mission-chat", "request", task_id, "running")
    store.admit_kanban_run(board=board, task_id=task_id, profile="worker-a", run_id=task.current_run_id,
                           claim_lock=task.claim_lock, creation_key="mission:report")
    lease_id = f"kanban:{task_id}:{task.current_run_id}"
    WorkerLeaseService(store).claim("mission-chat", task_id, "worker-a", lease_id=lease_id)
    client = TestClient(web_server.app, raise_server_exceptions=False)
    endpoint = f"/api/plugins/mission-control/missions/mission-chat/workers/{lease_id}"
    body = {"expected_run_id": task.current_run_id, "request_id": "office-message-one",
            "body": "Please check the totals"}

    assert client.post(endpoint + "/messages", json=body).status_code == 401
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    assert client.get(endpoint).json()["conversation_available"] is True
    first = client.post(endpoint + "/messages", json=body)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "recorded" and first.json()["replayed"] is False
    assert client.post(endpoint + "/messages", json=body).json()["replayed"] is True
    assert client.post(endpoint + "/messages", json={**body, "body": "Changed"}).status_code == 409
    assert client.get(endpoint).json()["conversation"][0]["delivery"] == "recorded"
    monkeypatch.setenv("NARA_KANBAN_BOARD", board)
    monkeypatch.setenv("NARA_KANBAN_TASK", task_id)
    monkeypatch.setenv("NARA_KANBAN_RUN_ID", str(task.current_run_id))
    monkeypatch.setenv("NARA_KANBAN_COMMENT_CURSOR", "0")
    monkeypatch.setenv("NARA_PROFILE", "worker-a")
    kanban_tools._comment_watermark.clear()
    attempts = []

    def steer(note):
        attempts.append(note)
        return len(attempts) > 1

    agent = SimpleNamespace(steer=steer)
    kanban_tools._comment_poll_last_attempt = 0
    assert kanban_tools.inject_new_comments_from_env(agent) is False
    assert client.get(endpoint).json()["conversation"][0]["delivery"] == "recorded"
    kanban_tools._comment_poll_last_attempt = 0
    assert kanban_tools.inject_new_comments_from_env(agent) is True
    assert client.get(endpoint).json()["conversation"][0]["delivery"] == "accepted"
    kanban_tools._comment_poll_last_attempt = 0
    assert kanban_tools.inject_new_comments_from_env(agent) is False
    assert len(attempts) == 2
    with connect_closing(board=board) as conn:
        kb.add_comment(conn, task_id, "worker-a", "Totals checked", run_id=task.current_run_id)
    detail = client.get(endpoint).json()
    assert [(row["role"], row["body"]) for row in detail["conversation"]] == [
        ("operator", "Please check the totals"), ("worker", "Totals checked")]
    assert detail["conversation"][0]["delivery"] == "accepted"

    with connect_closing(board=board) as conn, kb.write_txn(conn):
        conn.execute("UPDATE tasks SET status='done' WHERE id=?", (task_id,))
    archived = client.get(endpoint).json()
    assert archived["conversation_available"] is True
    assert [row["body"] for row in archived["conversation"]] == ["Please check the totals", "Totals checked"]
    assert archived["conversation"][0]["delivery"] == "accepted"
    assert client.post(endpoint + "/messages", json=body).json()["replayed"] is True
    assert client.post(endpoint + "/messages", json={**body,
                       "request_id": "office-message-two"}).status_code == 409
