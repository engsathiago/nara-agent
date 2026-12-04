"""Office stop follows a live Kanban run and its real OS process."""

from __future__ import annotations

import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from nara_cli import kanban_db, kanban_db_connect, kanban_db_dispatch, web_server
from nara_cli.kanban_operator import stop_active_task
from plugins.mission_control.contracts import Mission, MissionStatus
from plugins.mission_control.store import MissionStore
from plugins.mission_control.workers import WorkerLeaseService


@pytest.mark.platforms("posix")
def test_office_stops_only_the_fenced_worker_on_linked_board(tmp_path, monkeypatch):
    root = tmp_path / ".nara"
    root.mkdir()
    (root / "config.yaml").write_text("{}\n")
    profile = root / "profiles" / "successor"
    profile.mkdir(parents=True)
    (profile / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("NARA_HOME", str(root))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    kanban_db.create_board("mission-board")
    with kanban_db_connect.connect_closing(board="mission-board") as conn:
        task_id = kanban_db.create_task(conn, title="Run one task", board="mission-board")
        claimed = kanban_db.claim_task(conn, task_id)
        assert claimed is not None and claimed.current_run_id is not None
        run_id = claimed.current_run_id

    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(Mission(mission_id="office-owned", objective="Run one task", completion_criteria=["reviewed"]))
    store.request_task("office-owned", "run", {"title": "Run one task", "board": "mission-board"})
    store.link_task("office-owned", "run", task_id, "active")
    store.transition("office-owned", MissionStatus.PLANNED)
    store.transition("office-owned", MissionStatus.RUNNING)
    lease_id = f"kanban:{task_id}:{run_id}"
    WorkerLeaseService(store).claim("office-owned", task_id, "worker", lease_id=lease_id)
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        with kanban_db_connect.connect_closing(board="mission-board") as conn:
            kanban_db_dispatch._set_worker_pid(conn, task_id, child.pid, run_id=run_id,
                                               claim_lock=claimed.claim_lock)
            fingerprint = conn.execute("SELECT worker_started_at FROM tasks WHERE id = ?", (task_id,)).fetchone()[0]
        assert stop_active_task("mission-board", task_id, expected_run_id=run_id + 1) is None
        assert child.poll() is None
        url = f"/api/plugins/mission-control/missions/office-owned/workers/{lease_id}/stop"
        client = TestClient(web_server.app, raise_server_exceptions=False)
        assert client.post(url, json={"expected_run_id": run_id}).status_code == 401
        assert child.poll() is None
        client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
        assert client.post(url, json={"expected_run_id": run_id + 1}).status_code == 404
        assert client.post(url.replace("office-owned", "other"), json={"expected_run_id": run_id}).status_code == 404
        assert child.poll() is None
        with kanban_db_connect.connect_closing(board="mission-board") as conn:
            conn.execute("UPDATE tasks SET worker_started_at = ? WHERE id = ?", ("other-boot|other-start", task_id))
        assert client.post(url, json={"expected_run_id": run_id}).status_code == 409
        assert child.poll() is None
        with kanban_db_connect.connect_closing(board="mission-board") as conn:
            conn.execute("UPDATE tasks SET worker_started_at = ? WHERE id = ?", (fingerprint, task_id))

        response = client.post(url, json={"expected_run_id": run_id})
        assert response.status_code == 200, response.text
        assert response.json()["run_id"] == run_id
        assert response.json()["termination_attempted"] is True
        assert child.wait(timeout=10) != 0
        with kanban_db_connect.connect_closing(board="mission-board") as conn:
            task = kanban_db.get_task(conn, task_id)
            assert task.status == "blocked" and task.current_run_id is None
            assert task.claim_lock is None
            kinds = [event.kind for event in kanban_db.list_events(conn, task_id)]
            assert "operator_stopped" in kinds and "operator_stop_termination" in kinds
        assert store.get("office-owned").task_states[task_id] == "blocked"
        reassign_url = f"/api/plugins/mission-control/missions/office-owned/tasks/{task_id}/reassign"
        response = client.post(reassign_url, json={"profile": "successor", "expected_assignee": None})
        assert response.status_code == 200, response.text
        assert response.json()["assignment"] == {
            "status": "blocked", "assignee": "successor", "reassignable": True,
        }
        assert client.post(url, json={"expected_run_id": run_id}).status_code in {404, 409}
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)
