"""Atomic queued-task assignment primitive for operator surfaces."""

from __future__ import annotations

import sqlite3
from typing import Optional

from nara_cli import kanban_db as _kb


def reassign_unclaimed_task(
    conn: sqlite3.Connection, task_id: str, profile: str, *,
    expected_assignee: Optional[str], board: str,
) -> bool:
    """CAS an unclaimed queued task's assignee; never interrupt a live run."""
    profile = _kb._canonical_assignee(profile)
    expected_assignee = _kb._canonical_assignee(expected_assignee)
    with _kb.write_txn(conn):
        row = conn.execute(
            "SELECT status, claim_lock, current_run_id, assignee FROM tasks WHERE id = ?", (task_id,),
        ).fetchone()
        if (row is None or row["status"] not in {"todo", "ready", "blocked"}
                or row["claim_lock"] is not None or row["current_run_id"] is not None
                or row["assignee"] != expected_assignee):
            return False
        if row["assignee"] == profile:
            return True
        conn.execute(
            "UPDATE tasks SET assignee = ?, consecutive_failures = 0, last_failure_error = NULL "
            "WHERE id = ?", (profile, task_id),
        )
        _kb._append_event(conn, task_id, "assigned", {"assignee": profile, "from": row["assignee"]})
    _kb.notify_task_updated(conn, task_id, ("assignee",), board=board)
    return True
