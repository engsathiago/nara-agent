"""Check the gate rejects a stale tool receipt after the gateway restart."""
import json
import sqlite3

import pytest

from evals.telegram_mission_gate.run import MISSION_ID, verify_transcript


@pytest.mark.parametrize("receipt_session", ["same-session", "other-session"])
def test_second_receipt_must_match_durable_goal(tmp_path, receipt_session):
    session = "same-session"
    mission = {"events": [1, 2, 3, 4], "goal_ref": {"session_id": session}}
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("CREATE TABLE messages(id INTEGER PRIMARY KEY, role, content, session_id)")
        db.execute("CREATE TABLE state_meta(key, value)")
        db.execute("INSERT INTO state_meta VALUES (?, ?)", ("goal:" + session, '{"goal":"continue"}'))
        for turn, receipt_id in enumerate([session, receipt_session], 1):
            text = f"Turno {turn}. Retome a missão {MISSION_ID}."
            receipt = {"mission_id": MISSION_ID, "session_id": receipt_id,
                       "event_count": 4, "status": "running"}
            db.executemany("INSERT INTO messages(role, content, session_id) VALUES (?, ?, ?)",
                           [("user", text, session), ("tool", json.dumps(receipt), session)])
    if receipt_session == session:
        assert verify_transcript(tmp_path, mission, 2)["goal"] == "continue"
    else:
        with pytest.raises(RuntimeError, match="tool receipts"):
            verify_transcript(tmp_path, mission, 2)
