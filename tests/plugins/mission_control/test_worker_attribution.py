"""A task's lease is not a worker trace until its run admission identifies a session."""

import json
import sqlite3
from dataclasses import replace

from plugins.mission_control.contracts import Mission
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.worker_attribution import admitted_context_grant, admitted_session


def test_admission_joins_exact_run_worker_and_session_and_rejects_ambiguous_history(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_KANBAN_HOME", str(tmp_path))
    board = tmp_path / "kanban.db"
    with sqlite3.connect(board) as db:
        db.execute("CREATE TABLE task_runs (id INTEGER, task_id TEXT, profile TEXT)")
        db.execute("CREATE TABLE task_events (task_id TEXT, run_id INTEGER, kind TEXT, payload TEXT)")
        db.execute("INSERT INTO task_runs VALUES (7, 'task-one', 'worker-a')")
        marker = {"session_id": "session-a", "request_id": 'kanban:["default","task-one",7]'}
        db.execute("INSERT INTO task_events VALUES (?, ?, ?, ?)",
                   ("task-one", 7, "owner_admitted", json.dumps(marker)))
    mission = replace(Mission(mission_id="mission-one", objective="work", completion_criteria=["done"]),
                      task_requests={"request": {"status": "linked", "task_id": "task-one",
                                                 "spec": {"board": "default"}}},
                      run_admissions={"grant": {"task_id": "task-one", "run_id": 7, "profile": "worker-a",
                                                "context_grant": {"source": "kanban-policy-v1",
                                                                  "sha256": "a" * 64, "size_bytes": 217}}})
    lease = {"task_id": "task-one", "lease_id": "kanban:task-one:7", "worker_id": "worker-a"}
    assert admitted_session(mission, lease) == "session-a"
    assert admitted_context_grant(mission, lease, admitted_session(mission, lease)) == {
        "source": "kanban-policy-v1", "sha256": "a" * 64, "size_bytes": 217}
    assert admitted_context_grant(mission, lease, None) is None
    assert admitted_context_grant(mission, {**lease, "worker_id": "worker-b"}, "session-a") is None
    assert admitted_session(mission, {**lease, "worker_id": "worker-b"}) is None
    assert admitted_session(mission, {**lease, "lease_id": "kanban:task-one:8"}) is None
    assert admitted_session(replace(mission, task_requests={"request": {"status": "linked",
                              "task_id": "task-one", "spec": {}}}), lease) is None
    with sqlite3.connect(board) as db:
        db.execute("INSERT INTO task_events VALUES (?, ?, ?, ?)",
                   ("task-one", 7, "owner_admitted", json.dumps(marker)))
    assert admitted_session(mission, lease) is None


def test_ledger_worker_projection_filters_task_events_by_admitted_session(tmp_path):
    ledger = ExperienceLedger(tmp_path / "ledger.db")
    for session in ("session-a", "session-b"):
        ledger.record(kind="tool.completed", mission_id="mission-one", task_id="task-one",
                      session_id=session, turn_id=f"turn-{session}", tool="read_file", status="ok",
                      payload={"artifact_ids": [f"sha256:{session}"]})
        ledger.record(kind="llm.completed", mission_id="mission-one", task_id="task-one",
                      session_id=session, input_tokens=3, output_tokens=2, cost_usd=.01)
    all_task = ledger.office_task_evidence("mission-one", "task-one")
    worker = ledger.office_task_evidence("mission-one", "task-one", session_id="session-a")
    assert len(all_task["activity"]) == 2 and all_task["usage"]["llm_calls"] == 2
    assert len(worker["activity"]) == 1 and worker["usage"]["llm_calls"] == 1
