"""Check Mission Control admission through restarted Kanban dispatchers."""

from __future__ import annotations

from collections import Counter
from contextlib import closing
import json
import signal
import subprocess
import sys
from types import SimpleNamespace
import asyncio

import pytest

from nara_cli import kanban_db
from nara_cli.kanban_db_connect import connect_closing
from plugins.mission_control.contracts import Mission, Receipt
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore


_DISPATCH = """
import json, os, signal, sys

from nara_cli.kanban_db import scoped_current_board
from nara_cli.kanban_db_connect import connect_closing
from nara_cli.kanban_db_dispatch import dispatch_once
from nara_cli.plugins import discover_plugins, has_hook
from plugins.mission_control.store import MissionStore

board, mode, gate = sys.argv[1:]
discover_plugins()
assert has_hook("pre_kanban_dispatch"), "Mission Control must be loaded"
if gate == "store_unavailable":
    def unavailable():
        raise OSError("fixture: store unavailable")
    MissionStore.open_default = staticmethod(unavailable)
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
@pytest.mark.parametrize(
    "gate", ["needs_input", "cancelled", "pending_receipt", "unlinked", "store_unavailable", "active", "budget_capped"],
)
def test_dispatcher_restart_cannot_spawn_a_held_mission_task(tmp_path, monkeypatch, gate):
    home = tmp_path / "profile"
    home.mkdir()
    (home / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("NARA_HOME", str(home))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(home))
    board = "admission-restart"
    kanban_db.create_board(board)

    store = MissionStore.open_default()
    budget = {"budget_usd": 2.0} if gate == "budget_capped" else {"max_seconds": 300, "budget_usd": None}
    store.create(Mission(mission_id="mission", objective="Run work", completion_criteria=["done"], budget=budget))
    store.transition("mission", "planned")
    store.transition("mission", "running")
    key = "mission:mission:task:work"
    with connect_closing(board=board) as conn:
        owned = kanban_db.create_task(conn, title="Mission work", assignee="default",
                                      board=board, idempotency_key=key)
        ordinary = kanban_db.create_task(conn, title="Ordinary work", assignee="default", board=board)
    store.request_task("mission", "work", {"board": board, "idempotency_key": key})
    if gate != "unlinked":
        store.link_task("mission", "work", owned, "ready")
    if gate == "pending_receipt":
        ReceiptStore(store).prepare(Receipt(
            receipt_id="prior-effect", mission_id="mission", task_id=owned,
            intention="submit report", agent_id="prior-worker", tool="terminal",
            target="fixture", idempotency_key="prior-effect",
        ))
    elif gate in {"needs_input", "cancelled"}:
        store.transition("mission", gate)

    command = [sys.executable, "-c", _DISPATCH, board]
    killed = subprocess.run([*command, "preflight", gate], capture_output=True, text=True,
                            timeout=30, check=False)
    assert killed.returncode == -signal.SIGKILL, killed.stderr

    attempts = Counter()
    for _ in range(2):
        restarted = subprocess.run([*command, "dispatch", gate], capture_output=True, text=True,
                                   timeout=30, check=False)
        assert restarted.returncode == 0, restarted.stderr
        lines = [line for line in restarted.stdout.splitlines() if line.startswith("SPAWN_ATTEMPTS=")]
        assert len(lines) == 1, restarted.stdout
        attempts.update(json.loads(lines[0].removeprefix("SPAWN_ATTEMPTS=")))

    assert attempts[ordinary] == 1
    assert attempts[owned] == (1 if gate == "active" else 0)
    with connect_closing(board=board) as conn:
        task = kanban_db.get_task(conn, owned)
        if gate == "active":
            assert task.status == "running" and task.current_run_id is not None
        else:
            assert task.status == "ready" and task.current_run_id is None
        if gate == "budget_capped":
            rows = conn.execute(
                "SELECT payload FROM task_events WHERE task_id = ? AND kind = 'respawn_guarded'", (owned,),
            ).fetchall()
            assert {json.loads(row["payload"])["reason"] for row in rows} == {"budget_unavailable"}


@pytest.mark.parametrize("change", ["cancelled", "pending_receipt"])
def test_owner_rechecks_mission_after_claim_before_first_admission(tmp_path, monkeypatch, change):
    """A cancellation or unsettled effect during session creation cannot start the worker."""
    from gateway.session_contract import SessionActor
    from gateway.session_kanban import run_task
    from nara_cli.plugins import discover_plugins
    from nara_state_runtime import RuntimeStoreError

    home = tmp_path / "profile"
    home.mkdir()
    (home / "config.yaml").write_text("plugins:\n  enabled:\n    - mission_control\n")
    monkeypatch.setenv("NARA_HOME", str(home))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(home))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr("nara_cli.profiles.resolve_profile_env", lambda _: str(home))
    discover_plugins(force=True)

    board = "owner-admission"
    kanban_db.create_board(board)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = MissionStore.open_default()
    store.create(Mission(mission_id="mission", objective="Work", completion_criteria=["done"]))
    store.transition("mission", "planned")
    store.transition("mission", "running")
    key = "mission:mission:task:work"
    with connect_closing(board=board) as conn:
        task_id = kanban_db.create_task(conn, title="Work", assignee="default", board=board,
                                        workspace_kind="dir", workspace_path=str(workspace), idempotency_key=key)
        kanban_db.recompute_ready(conn)
        claimed = kanban_db.claim_task(conn, task_id)
    store.request_task("mission", "work", {"board": board, "idempotency_key": key})
    store.link_task("mission", "work", task_id, "running")

    def create_local_session(authority, actor, params, *, trusted_policy=None, trusted_secrets=None):
        if change == "cancelled":
            store.transition("mission", "cancelled")
        else:
            ReceiptStore(store).prepare(Receipt(
                receipt_id="prior-effect", mission_id="mission", task_id=task_id,
                intention="send", agent_id="worker", tool="terminal", target="fixture",
                idempotency_key="prior-effect",
            ))
        return SimpleNamespace(session_id="owner-session", profile_id=str(home))

    monkeypatch.setattr("gateway.run._load_gateway_config", lambda: {
        "model": {"default": "loop-model", "provider": "custom"},
        "platform_toolsets": {"cli": ["terminal"]},
    })
    monkeypatch.setattr("gateway.session_local.create_local_session", create_local_session)
    calls = []

    async def submit(*args, **kwargs):
        calls.append("submit")

    async def resume(*args, **kwargs):
        calls.append("resume")

    authority = SimpleNamespace(profile_id=str(home), db=SimpleNamespace(
        get_session=lambda _: None, db_path=str(home / "sessions.db")), submit=submit)
    actor = SessionActor("owner", str(home), frozenset({"session:create"}), "transport")
    connection = SimpleNamespace(authority=authority, actor=actor, native_owner=True, resume=resume)
    params = dict(board=board, task_id=task_id, run_id=claimed.current_run_id, claim_lock=claimed.claim_lock)
    with pytest.raises(RuntimeStoreError, match="mission_admission"):
        asyncio.run(run_task(connection, params))
    assert calls == []
    with connect_closing(board=board) as conn:
        assert conn.execute("SELECT count(*) FROM task_events WHERE task_id=? AND kind='owner_admitted'",
                            (task_id,)).fetchone()[0] == 0


@pytest.mark.parametrize("gate", ["missing_marker", "missing_grant", "cancelled", "pending_receipt"])
def test_worker_bind_requires_exact_owner_admission_and_live_mission(tmp_path, monkeypatch, gate):
    from gateway.session_kanban import bind_worker_context
    from nara_state_runtime import RuntimeStoreError

    home = tmp_path / "profile"
    home.mkdir()
    (home / "config.yaml").write_text("plugins:\n  enabled:\n    - mission_control\n")
    monkeypatch.setenv("NARA_HOME", str(home))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(home))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    board = "worker-bind"
    kanban_db.create_board(board)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = MissionStore.open_default()
    store.create(Mission(mission_id="mission", objective="Work", completion_criteria=["done"]))
    store.transition("mission", "planned")
    store.transition("mission", "running")
    key = "mission:mission:task:work"
    with connect_closing(board=board) as conn:
        task_id = kanban_db.create_task(conn, title="Work", assignee="default", board=board,
                                        workspace_kind="dir", workspace_path=str(workspace), idempotency_key=key)
        kanban_db.recompute_ready(conn)
        claimed = kanban_db.claim_task(conn, task_id)
    store.request_task("mission", "work", {"board": board, "idempotency_key": key})
    store.link_task("mission", "work", task_id, "running")
    admission = store.admit_kanban_run(board=board, task_id=task_id, profile="default",
        run_id=claimed.current_run_id, claim_lock=claimed.claim_lock, creation_key=key)
    if gate != "missing_marker":
        request_id = "kanban:" + json.dumps([board, task_id, claimed.current_run_id], separators=(",", ":"))
        with connect_closing(board=board) as conn:
            with kanban_db.write_txn(conn):
                payload = {"request_id": request_id, "session_id": "owner-session"}
                if gate != "missing_grant":
                    payload["mission_admission"] = admission
                kanban_db._append_event(conn, task_id, "owner_admitted",
                                        payload,
                                        run_id=claimed.current_run_id)
    if gate == "cancelled":
        store.transition("mission", "cancelled")
    elif gate == "pending_receipt":
        ReceiptStore(store).prepare(Receipt(
            receipt_id="prior-effect", mission_id="mission", task_id=task_id,
            intention="send", agent_id="worker", tool="terminal", target="fixture",
            idempotency_key="prior-effect",
        ))
    context = {
        "task_id": task_id, "board": board, "db": str(kanban_db.kanban_db_path(board=board)),
        "run_id": claimed.current_run_id, "claim_lock": claimed.claim_lock,
        "workspace": str(workspace), "workspaces_root": str(kanban_db.workspaces_root(board=board)),
        "profile": "default", "branch": None, "tenant": None,
        "goal_mode": False, "max_runtime_seconds": 300,
    }
    frame = {"policy": {"source": "kanban", "kanban_json": json.dumps(context)}}
    expected = "stale_kanban_claim" if gate == "missing_marker" else "mission_admission"
    with pytest.raises(RuntimeStoreError, match=expected):
        bind_worker_context(frame)
    with connect_closing(board=board) as conn:
        assert conn.execute("SELECT count(*) FROM task_events WHERE task_id=? AND kind='worker_bound'",
                            (task_id,)).fetchone()[0] == 0
