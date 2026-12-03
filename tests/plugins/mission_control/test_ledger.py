from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from plugins.mission_control.contracts import Mission
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.store import MissionStore


def test_ledger_builds_navigable_tree_without_full_result_content(tmp_path):
    missions = MissionStore(tmp_path / "missions.db")
    missions.create(Mission(
        mission_id="mission-1", objective="build", completion_criteria=["built"],
    ))
    missions.request_task("mission-1", "build", {"title": "build"})
    missions.link_task("mission-1", "build", "task-1", "running")
    ledger = ExperienceLedger(tmp_path / "ledger.db")
    ledger.record(
        event_id="tool-1",
        kind="tool.completed",
        mission_id="mission-1",
        task_id="task-1",
        session_id="session-1",
        turn_id="turn-1",
        agent_id="worker-1",
        status="ok",
        tool="terminal",
        duration_ms=25,
        payload={"result_sha256": "abc", "result_size_bytes": 50000},
    )

    tree = ledger.mission_tree(missions, "mission-1")

    assert tree["tasks"][0]["agents"] == ["worker-1"]
    assert tree["tasks"][0]["turns"] == ["turn-1"]
    assert tree["tasks"][0]["tools"][0]["payload"]["result_sha256"] == "abc"
    assert "result_content" not in tree["tasks"][0]["tools"][0]["payload"]
    assert tree["totals"]["duration_ms"] == 25


def test_ledger_event_ids_are_idempotent(tmp_path):
    ledger = ExperienceLedger(tmp_path / "ledger.db")
    common = {
        "event_id": "same", "kind": "tool.completed", "mission_id": "mission-1",
        "payload": {"result_sha256": "abc"},
    }

    ledger.record(**common)
    ledger.record(**common)

    assert len(ledger.events("mission-1")) == 1


def test_retention_status_survives_restart_and_office_limit_preserves_originals(tmp_path, monkeypatch):
    home = tmp_path / "profile"
    monkeypatch.setenv("NARA_HOME", str(home))
    ledger = ExperienceLedger.open_default()
    assert ledger.retention_status()["state"] == "not_created"
    assert not ledger.path.exists()

    status_script = """\
import argparse
from plugins.mission_control.cli import mission_command, register_cli
parser = argparse.ArgumentParser()
register_cli(parser)
mission_command(parser.parse_args(['ledger-retention']))
"""
    absent = subprocess.run(
        [sys.executable, "-c", status_script], cwd=Path(__file__).resolve().parents[3],
        env=os.environ.copy(), capture_output=True, text=True, check=True,
    )
    assert json.loads(absent.stdout)["state"] == "not_created"
    assert not ledger.path.exists()

    for number in range(30):
        ledger.record(event_id=f"event-{number}", mission_id="mission-1",
                      kind="tool.completed", tool="terminal", payload={"sequence": number})
    assert len(ledger.recent_tool_activity(["mission-1"])) == 24

    # A new process reads the same profile after the original writer is gone.
    originals_script = """\
import json
from plugins.mission_control.ledger import ExperienceLedger
print(json.dumps([row['payload']['sequence'] for row in ExperienceLedger.open_default().events('mission-1')]))
"""
    process = subprocess.run(
        [sys.executable, "-c", status_script + originals_script],
        cwd=Path(__file__).resolve().parents[3],
        env=os.environ.copy(), capture_output=True, text=True, check=True,
    )
    status, originals = process.stdout.split("\n[", 1)
    report = json.loads(status)
    assert report["state"] == "available"
    assert report["policy"] == "preserve_originals"
    assert report["automatic_expiry_days"] is None
    assert report["event_count"] == 30
    assert report["database_bytes"] > 0
    assert report["oldest_event_at"] and report["newest_event_at"]
    assert json.loads("[" + originals) == list(range(30))
