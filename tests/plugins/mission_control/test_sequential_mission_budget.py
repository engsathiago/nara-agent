"""A conversation may start another capped mission after its first mission ends."""

import sqlite3

import pytest

from agent.local_mission_budget import LocalMissionBudgetStore
from agent.request_cost_budget import _contracts
from nara_cli.goals import GoalManager
from nara_state import SessionDB
from plugins.mission_control.contracts import MissionStatus
from plugins.mission_control.mission_surface import start_mission_tool
from plugins.mission_control.store import MissionStore


def _restore_legacy_participant_key(path):
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        workers = conn.execute("SELECT * FROM mission_request_workers").fetchall()
        reservations = conn.execute("SELECT * FROM mission_request_reservations").fetchall()
        conn.execute("DROP TABLE mission_request_reservations")
        conn.execute("DROP TABLE mission_request_workers")
        conn.execute("""CREATE TABLE mission_request_workers (
            worker_session_id TEXT PRIMARY KEY,
            mission_id TEXT NOT NULL REFERENCES mission_request_budgets(mission_id),
            limit_microusd INTEGER NOT NULL,
            reserved_microusd INTEGER NOT NULL DEFAULT 0
        )""")
        conn.execute("""CREATE TABLE mission_request_reservations (
            request_id TEXT PRIMARY KEY,
            mission_id TEXT NOT NULL REFERENCES mission_request_budgets(mission_id),
            worker_session_id TEXT NOT NULL REFERENCES mission_request_workers(worker_session_id),
            contract_id TEXT NOT NULL,
            ceiling_microusd INTEGER NOT NULL,
            admitted_at REAL NOT NULL,
            response_status INTEGER
        )""")
        conn.executemany("INSERT INTO mission_request_workers VALUES(?,?,?,?)", workers)
        conn.executemany("INSERT INTO mission_request_reservations VALUES(?,?,?,?,?,?,?)", reservations)
        conn.commit()


@pytest.mark.parametrize("legacy_schema", [None, "sessiondb", "raw"])
def test_sequential_budgeted_missions_keep_each_reservation(tmp_path, monkeypatch, legacy_schema):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    session_id = "same-chat"
    contracts = _contracts([{
        "contract_id": "primary", "provider": "custom", "base_url": "http://127.0.0.1:9/v1",
        "model": "fixture", "max_request_cost_usd": .01,
    }])
    db = SessionDB(tmp_path / "state.db")
    budget = LocalMissionBudgetStore(db, session_id)
    try:
        first = start_mission_tool("First report", ["First exists"], session_id=session_id,
                                   tool_call_id="first", budget_usd=.02)
        assert first["status"] == "running"
        budget.open_request_cost_budget(first["mission_id"], 20000, contracts)
        budget.reserve_request_cost(first["mission_id"], "primary", 10000)
        MissionStore.open_default().transition(first["mission_id"], MissionStatus.CANCELLED)
        GoalManager(session_id=session_id).mark_done("First mission ended")
        if legacy_schema:
            db.close()
            _restore_legacy_participant_key(tmp_path / "state.db")
            if legacy_schema == "raw":
                from nara_state_schema import reconcile_state_schema

                with sqlite3.connect(tmp_path / "state.db") as conn:
                    reconcile_state_schema(conn)
            db = SessionDB(tmp_path / "state.db")
            budget = LocalMissionBudgetStore(db, session_id)

        second = start_mission_tool("Second report", ["Second exists"], session_id=session_id,
                                    tool_call_id="second", budget_usd=.02)
        assert second["status"] == "running", second
        budget.open_request_cost_budget(second["mission_id"], 20000, contracts)
        budget.reserve_request_cost(second["mission_id"], "primary", 10000)
        with db._read_ctx() as conn:
            rows = conn.execute("SELECT mission_id,reserved_microusd FROM mission_request_workers "
                                "WHERE worker_session_id=? ORDER BY mission_id", (session_id,)).fetchall()
            requests = conn.execute("SELECT mission_id FROM mission_request_reservations "
                                    "WHERE worker_session_id=? ORDER BY mission_id", (session_id,)).fetchall()
        assert [(row[0], row[1]) for row in rows] == [
            (mission_id, 10000) for mission_id in sorted([first["mission_id"], second["mission_id"]])]
        assert [row[0] for row in requests] == sorted([first["mission_id"], second["mission_id"]])
        assert db._read_one("PRAGMA foreign_key_check") is None
    finally:
        db.close()
