"""Resume the Office lease projection after a dead-worker observer is lost."""

import signal
import subprocess
import sys

import pytest

from nara_cli import kanban_db, kanban_db_connect, kanban_db_dispatch
from nara_cli.plugins import get_plugin_manager
from plugins.mission_control.contracts import LeaseStatus, Mission
from plugins.mission_control.store import MissionStore
from plugins.mission_control.workers import WorkerLeaseService, claim_from_kanban


@pytest.mark.platforms("posix")
def test_retry_projects_new_run_after_dispatcher_dies_before_exit_hook(tmp_path, monkeypatch):
    home = tmp_path / "nara"
    home.mkdir()
    (home / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("NARA_HOME", str(home))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(home))
    monkeypatch.setenv("NARA_KANBAN_CRASH_GRACE_SECONDS", "0")
    board = "worker-restart"
    kanban_db.create_board(board)
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(mission_id="mission", objective="run", completion_criteria=["done"]))
    manager = get_plugin_manager()
    monkeypatch.setitem(manager._hooks, "kanban_task_claimed", [
        lambda **context: claim_from_kanban(store=store, **context),
    ])

    with kanban_db.scoped_current_board(board), kanban_db_connect.connect_closing(board=board) as conn:
        task_id = kanban_db.create_task(conn, title="Run work", assignee="worker", board=board)
        store.request_task("mission", "run", {"title": "Run work", "board": board})
        store.link_task("mission", "run", task_id, "active")
        first = kanban_db.claim_task(conn, task_id)
        assert first is not None and first.current_run_id is not None
        first_lease = f"kanban:{task_id}:{first.current_run_id}"

        with subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"],
                              stdin=subprocess.PIPE) as worker:
            try:
                kanban_db_dispatch._set_worker_pid(conn, task_id, worker.pid, run_id=first.current_run_id,
                                                    claim_lock=first.claim_lock)
            finally:
                worker.kill()
                worker.wait(timeout=10)

        # Use the real reclaim path in a separate process and kill it at the
        # observer boundary, after the board recovery has committed.
        crashed_dispatcher = subprocess.run([sys.executable, "-c", """
import os, signal, sys
from nara_cli import kanban_db as kb, kanban_db_connect, kanban_db_dispatch

board = sys.argv[1]
kb._kanban_observer_consumed = lambda name: name == "on_kanban_worker_exited"
def crash_before_notification(name, *_args, **_kwargs):
    if name == "on_kanban_worker_exited":
        os.kill(os.getpid(), signal.SIGKILL)
kb._fire_kanban_lifecycle_hook = crash_before_notification
with kb.scoped_current_board(board), kanban_db_connect.connect_closing(board=board) as conn:
    kanban_db_dispatch.detect_crashed_workers(conn, board=board)
""", board], timeout=20, check=False)
        assert crashed_dispatcher.returncode == -signal.SIGKILL

    reopened = MissionStore(store.path)
    leases = WorkerLeaseService(reopened)
    assert leases.get("mission", first_lease).status is LeaseStatus.ACTIVE
    monkeypatch.setitem(manager._hooks, "kanban_task_claimed", [
        lambda **context: claim_from_kanban(store=reopened, **context),
    ])

    with kanban_db.scoped_current_board(board), kanban_db_connect.connect_closing(board=board) as conn:
        assert kanban_db.get_task(conn, task_id).status == "ready"
        second = kanban_db.claim_task(conn, task_id)
        assert second is not None and second.current_run_id != first.current_run_id
        second_lease = f"kanban:{task_id}:{second.current_run_id}"
        assert leases.get("mission", second_lease).status is LeaseStatus.ACTIVE
        claim_from_kanban(task_id=task_id, assignee="worker", board=board,
                          run_id=second.current_run_id, store=reopened)

    assert [(lease.lease_id, lease.status) for lease in leases.leases("mission")] == [
        (first_lease, LeaseStatus.RELEASED), (second_lease, LeaseStatus.ACTIVE),
    ]
