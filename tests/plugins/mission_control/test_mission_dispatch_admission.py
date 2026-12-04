"""Exercise the Mission Control admission gap through restarted Kanban dispatchers."""

from __future__ import annotations

from collections import Counter
import json
import signal
import subprocess
import sys

import pytest

from nara_cli import kanban_db
from nara_cli.kanban_db_connect import connect_closing
from plugins.mission_control.contracts import Mission, Receipt
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore


class UnsafeMissionSpawn(AssertionError):
    """A mission that requires reconciliation reached the worker spawn boundary."""


_DISPATCH = """
import json, os, signal, sys

from nara_cli.kanban_db import scoped_current_board
from nara_cli.kanban_db_connect import connect_closing
from nara_cli.kanban_db_dispatch import dispatch_once
from nara_cli.plugins import discover_plugins, has_hook

board, mode = sys.argv[1:]
discover_plugins()
assert has_hook("kanban_task_claimed"), "Mission Control must be loaded"
spawned = []

def record_spawn(task, _workspace):
    spawned.append(task.id)

with scoped_current_board(board), connect_closing(board=board) as conn:
    dispatch_once(conn, board=board, dry_run=mode == "preflight", spawn_fn=record_spawn,
                  max_spawn=10, ttl_seconds=300)
if mode == "preflight":
    assert not spawned
    os.kill(os.getpid(), signal.SIGKILL)
print("SPAWN_ATTEMPTS=" + json.dumps(spawned))
"""


@pytest.mark.platforms("posix")
@pytest.mark.xfail(strict=True, raises=UnsafeMissionSpawn,
                   reason="Mission Control has no fail-closed dispatcher admission")
@pytest.mark.parametrize("gate", ["needs_input", "cancelled", "pending_receipt"])
def test_dispatcher_restart_cannot_spawn_a_held_mission_task(tmp_path, monkeypatch, gate):
    home = tmp_path / "profile"
    home.mkdir()
    (home / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("NARA_HOME", str(home))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(home))
    board = "admission-restart"
    kanban_db.create_board(board)

    store = MissionStore.open_default()
    store.create(Mission(mission_id="mission", objective="Run work", completion_criteria=["done"]))
    store.transition("mission", "planned")
    store.transition("mission", "running")
    key = "mission:mission:task:work"
    with connect_closing(board=board) as conn:
        owned = kanban_db.create_task(conn, title="Mission work", assignee="default",
                                      board=board, idempotency_key=key)
        ordinary = kanban_db.create_task(conn, title="Ordinary work", assignee="default", board=board)
    store.request_task("mission", "work", {"board": board, "idempotency_key": key})
    store.link_task("mission", "work", owned, "ready")
    if gate == "pending_receipt":
        ReceiptStore(store).prepare(Receipt(
            receipt_id="prior-effect", mission_id="mission", task_id=owned,
            intention="submit report", agent_id="prior-worker", tool="terminal",
            target="fixture", idempotency_key="prior-effect",
        ))
    else:
        store.transition("mission", gate)

    command = [sys.executable, "-c", _DISPATCH, board]
    killed = subprocess.run([*command, "preflight"], capture_output=True, text=True,
                            timeout=30, check=False)
    assert killed.returncode == -signal.SIGKILL, killed.stderr

    attempts = Counter()
    for _ in range(2):
        restarted = subprocess.run([*command, "dispatch"], capture_output=True, text=True,
                                   timeout=30, check=False)
        assert restarted.returncode == 0, restarted.stderr
        lines = [line for line in restarted.stdout.splitlines() if line.startswith("SPAWN_ATTEMPTS=")]
        assert len(lines) == 1, restarted.stdout
        attempts.update(json.loads(lines[0].removeprefix("SPAWN_ATTEMPTS=")))

    assert attempts[ordinary] == 1
    assert attempts[owned] <= 1
    if attempts[owned]:
        raise UnsafeMissionSpawn(f"Mission card reached the spawn boundary with {gate}: {owned}")
    with connect_closing(board=board) as conn:
        assert kanban_db.get_task(conn, owned).status == "ready"
