"""A delayed terminal reaper must close the Office lease after a fenced stop."""

from __future__ import annotations

import subprocess
import sys

import pytest

from nara_cli import kanban_db, kanban_db_connect, kanban_db_dispatch
from nara_cli.kanban_operator import reassign_queued_task, stop_active_task, task_assignment
from nara_cli.plugins import get_plugin_manager
from plugins.mission_control.contracts import LeaseStatus, Mission, MissionStatus
from plugins.mission_control.kanban_stop_reconciliation import reconcile_operator_stops
from plugins.mission_control.store import MissionStore
from plugins.mission_control.workers import WorkerLeaseService


@pytest.mark.platforms("posix")
def test_delayed_stop_reaper_releases_only_after_process_exit(tmp_path, monkeypatch):
    home = tmp_path / ".nara"
    home.mkdir()
    (home / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("NARA_HOME", str(home))
    profile = home / "profiles" / "successor"
    profile.mkdir(parents=True)
    (profile / "config.yaml").write_text("{}\n")
    board = "stop-reconcile"
    kanban_db.create_board(board)
    with kanban_db_connect.connect_closing(board=board) as conn:
        task_id = kanban_db.create_task(conn, title="Stop a worker", board=board)
        claimed = kanban_db.claim_task(conn, task_id)
        assert claimed is not None and claimed.current_run_id is not None
        run_id = claimed.current_run_id

    store = MissionStore(tmp_path / "missions.db")
    mission_id = "reconcile-owned"
    store.create(Mission(mission_id=mission_id, objective="Stop a worker", completion_criteria=["reviewed"]))
    store.request_task(mission_id, "run", {"title": "Stop a worker", "board": board})
    store.link_task(mission_id, "run", task_id, "active")
    store.transition(mission_id, MissionStatus.PLANNED)
    store.transition(mission_id, MissionStatus.RUNNING)
    lease_id = f"kanban:{task_id}:{run_id}"
    leases = WorkerLeaseService(store)
    leases.claim(mission_id, task_id, "worker", lease_id=lease_id)

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        with kanban_db_connect.connect_closing(board=board) as conn:
            kanban_db_dispatch._set_worker_pid(conn, task_id, child.pid, run_id=run_id,
                                               claim_lock=claimed.claim_lock)
        with monkeypatch.context() as patch:
            patch.setattr(kanban_db_dispatch, "_terminate_reclaimed_worker",
                          lambda *_args, **_kwargs: {"terminated": False,
                                                     "termination_attempted": True})
            result = stop_active_task(board, task_id, expected_run_id=run_id)
        assert result is not None and result["terminated"] is False
        assert child.poll() is None
        assert not reassign_queued_task(board, task_id, "successor", expected_assignee=None)
        assert task_assignment(board, task_id)["reassignable"] is False
        with kanban_db_connect.connect_closing(board=board) as conn:
            assert not kanban_db.unblock_task(conn, task_id)
            kanban_db_dispatch.dispatch_once(conn, board=board)
        assert task_assignment(board, task_id) == {
            "status": "blocked", "assignee": None, "reassignable": False,
        }
        assert reconcile_operator_stops(board=board, store=store) == 0
        assert reconcile_operator_stops(board=board, dry_run=True, store=store) == 0
        assert leases.get(mission_id, lease_id).status is LeaseStatus.ACTIVE

        manager = get_plugin_manager()
        previous_hooks = list(manager._hooks.get("on_kanban_dispatch_tick", []))
        manager._hooks["on_kanban_dispatch_tick"] = [
            lambda **context: reconcile_operator_stops(store=store, **context)]
        try:
            with kanban_db_connect.connect_closing(board=board) as conn:
                conn.execute("UPDATE task_runs SET ended_at = 0 WHERE id = ?", (run_id,))
                result = kanban_db_dispatch.dispatch_once(conn, board=board)
                assert task_id in result.reaped_terminal_workers
                kanban_db_dispatch.dispatch_once(conn, board=board)
        finally:
            manager._hooks["on_kanban_dispatch_tick"] = previous_hooks
        child.wait(timeout=10)
        assert leases.get(mission_id, lease_id).status is LeaseStatus.CANCELLED
        assert task_assignment(board, task_id)["reassignable"] is True
        assert reassign_queued_task(board, task_id, "successor", expected_assignee=None)
        assert task_assignment(board, task_id) == {
            "status": "blocked", "assignee": "successor", "reassignable": True,
        }
        assert reconcile_operator_stops(board=board, store=store) == 0
        with kanban_db_connect.connect_closing(board=board) as conn:
            events = [event for event in kanban_db.list_events(conn, task_id)
                      if event.kind == "operator_stop_lease_reconciled"]
            assert len(events) == 1 and events[0].run_id == run_id
            assert kanban_db.unblock_task(conn, task_id)
            assert kanban_db.get_task(conn, task_id).status == "ready"
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)
