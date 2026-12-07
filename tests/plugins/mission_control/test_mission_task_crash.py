"""A real SIGKILL around Kanban creation must replay one durable mission task."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from datetime import UTC, datetime

import pytest

from plugins.mission_control.contracts import Mission
from plugins.mission_control.kanban_bridge import recover_pending_task_creations
from plugins.mission_control.store import MissionStore


@pytest.mark.platforms("posix")
@pytest.mark.parametrize("stage", ["after_request", "after_create", "after_link"])
def test_killed_task_creation_replays_one_canonical_task(tmp_path, monkeypatch, stage):
    home = tmp_path / "profile"
    monkeypatch.setenv("NARA_HOME", str(home))
    store = MissionStore.open_default()
    store.create(Mission(
        mission_id="mission-1", objective="Build report", completion_criteria=["report exists"],
    ))
    env = {key: value for key, value in os.environ.items()
           if key in {"PATH", "SYSTEMROOT", "WINDIR", "TZ", "LANG", "NARA_HOME"}}
    command = [sys.executable, "-m", "tests.plugins.mission_control.mission_task_crash_worker"]
    killed = subprocess.run([*command, stage], env=env, capture_output=True, text=True,
                            timeout=30, check=False)
    assert killed.returncode == -signal.SIGKILL, killed.stderr

    key = "mission:mission-1:task:research"

    def canonical_rows():
        from nara_cli.kanban_db_connect import connect_closing

        with connect_closing() as conn:
            return conn.execute(
                "SELECT id, status FROM tasks WHERE idempotency_key = ?", (key,),
            ).fetchall()

    before = store.get("mission-1")
    assert before.task_requests["research"]["status"] == (
        "linked" if stage == "after_link" else "requested"
    )
    rows = canonical_rows()
    assert len(rows) == (0 if stage == "after_request" else 1)
    if stage == "after_link":
        # Kanban only reuses a non-archived key. A completed link must not
        # call create again after its task is archived between crash and replay.
        from nara_cli.kanban_db import archive_task
        from nara_cli.kanban_db_connect import connect_closing

        with connect_closing() as conn:
            assert archive_task(conn, rows[0]["id"])

    resumed = subprocess.run([*command, "replay"], env=env, capture_output=True, text=True,
                             timeout=30, check=False)
    assert resumed.returncode == 0, resumed.stderr
    task = json.loads(resumed.stdout)
    assert task["ok"] is True
    assert task["task_id"] == canonical_rows()[0]["id"]
    assert len(canonical_rows()) == 1
    mission = MissionStore.open_default().get("mission-1")
    assert mission.task_requests["research"]["task_id"] == task["task_id"]
    events = MissionStore.open_default().events("mission-1")
    assert [event.event_type for event in events].count("mission.task_requested") == 1
    assert [event.event_type for event in events].count("mission.task_linked") == 1
    assert MissionStore.open_default().verify_projection("mission-1")


@pytest.mark.platforms("posix")
@pytest.mark.parametrize("stage", ["after_request", "after_create"])
def test_gateway_housekeeping_recovers_one_canonical_task(tmp_path, monkeypatch, stage):
    from nara_cli.kanban_db_connect import connect_closing

    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    store = MissionStore.open_default()
    store.create(Mission(mission_id="mission-1", objective="Build report", completion_criteria=["report exists"]))
    store.transition("mission-1", "planned")
    store.transition("mission-1", "running")
    command = [sys.executable, "-m", "tests.plugins.mission_control.mission_task_crash_worker"]
    killed = subprocess.run([*command, stage], capture_output=True, text=True, timeout=30, check=False)
    assert killed.returncode == -signal.SIGKILL, killed.stderr
    assert store.get("mission-1").task_requests["research"]["status"] == "requested"

    restarted = subprocess.run([*command, "housekeeping"], capture_output=True, text=True,
                               timeout=30, check=False)
    assert restarted.returncode == 0, restarted.stderr
    with connect_closing() as conn:
        rows = conn.execute("SELECT id, status FROM tasks").fetchall()
    mission = store.get("mission-1")
    links = [event for event in store.events("mission-1") if event.event_type == "mission.task_linked"]
    assert len(rows) == len(links) == 1
    task = rows[0]
    assert mission.task_requests["research"]["task_id"] == task["id"]
    assert mission.task_states[task["id"]] == task["status"]
    assert store.verify_projection("mission-1")


def test_housekeeping_does_not_race_a_request_from_this_gateway(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    store = MissionStore.open_default()
    store.create(Mission(mission_id="mission-1", objective="Build report", completion_criteria=["report exists"]))
    store.transition("mission-1", "planned")
    store.transition("mission-1", "running")
    started_at = datetime.now(UTC)
    spec = {"title": "Research", "assignee": "default", "body": "Find sources",
            "board": "default", "priority": 0, "parents": [], "goal_mode": True,
            "idempotency_key": "mission:mission-1:task:research"}
    store.request_task("mission-1", "research", spec)

    def unexpected_dispatch(_name, _args):
        raise AssertionError("in-flight request must not be replayed")

    assert recover_pending_task_creations(
        store, unexpected_dispatch, started_at=started_at, attempted=set(),
    ) == {"recovered": [], "failed": []}
    assert store.get("mission-1").task_requests["research"]["status"] == "requested"
