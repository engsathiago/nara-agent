"""A restarted supervisor reconciles an exact local write without replaying it."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json

from plugins.mission_control.effect_hooks import pre_tool_call
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.contracts import Mission, MissionStatus
from plugins.mission_control.store import MissionStore
from plugins.mission_control.supervisor import MissionSupervisor
from tools.file_tools import write_file_tool


def _prepare(tmp_path, monkeypatch, content: str):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(mission_id="file-recovery", objective="write a report",
                         completion_criteria=["report bytes match"]))
    store.transition("file-recovery", MissionStatus.PLANNED)
    store.transition("file-recovery", MissionStatus.RUNNING)
    store.request_task("file-recovery", "write", {"title": "write report"})
    store.link_task("file-recovery", "write", "task-1", "active")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr(ExperienceLedger, "open_default",
                        classmethod(lambda cls: ExperienceLedger(tmp_path / "ledger.db")))
    path = tmp_path / "report.txt"
    pre_tool_call(tool_name="write_file", args={"path": str(path), "content": content},
                  task_id="task-1", session_id="writer", turn_id="turn-1", tool_call_id="call-1")
    receipt = next(iter(store.get("file-recovery").receipts.values()))
    assert receipt["effect_status"] == "pending"
    assert receipt["expected_effect"]["kind"] == "local_file_sha256_v1"
    return store.path, path, receipt["receipt_id"]


def test_reopened_store_confirms_matching_destination_without_rewriting(tmp_path, monkeypatch):
    db_path, path, receipt_id = _prepare(tmp_path, monkeypatch, "finished\n")
    assert not json.loads(write_file_tool(str(path), "finished\n", task_id="task-1")).get("error")
    before = path.stat().st_mtime_ns
    restarted = MissionStore(db_path)

    assert MissionSupervisor(restarted).flag_preexisting_effects(
        started_at=datetime.now(UTC) + timedelta(seconds=1)) == []
    mission = restarted.get("file-recovery")
    receipt = mission.receipts[receipt_id]
    assert mission.status is MissionStatus.RUNNING
    assert receipt["effect_status"] == "confirmed"
    assert receipt["verification_status"] == "pass"
    assert receipt["observed_result"]["evidence_reference"].startswith("sha256:")
    assert path.stat().st_mtime_ns == before
    event_count = len(restarted.events("file-recovery"))
    assert MissionSupervisor(MissionStore(db_path)).flag_preexisting_effects(
        started_at=datetime.now(UTC) + timedelta(seconds=1)) == []
    assert len(restarted.events("file-recovery")) == event_count
    assert restarted.verify_projection("file-recovery")


def test_changed_destination_remains_blocked_and_unsettled(tmp_path, monkeypatch):
    db_path, path, receipt_id = _prepare(tmp_path, monkeypatch, "finished\n")
    path.write_text("different\n", encoding="utf-8")
    restarted = MissionStore(db_path)

    assert MissionSupervisor(restarted).flag_preexisting_effects(
        started_at=datetime.now(UTC) + timedelta(seconds=1)) == ["file-recovery"]
    mission = restarted.get("file-recovery")
    assert mission.status is MissionStatus.NEEDS_INPUT
    assert mission.receipts[receipt_id]["effect_status"] == "pending"
    assert path.read_text(encoding="utf-8") == "different\n"
