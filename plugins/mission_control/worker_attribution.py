"""Read-only proof that one Kanban lease ran in one gateway session."""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from nara_cli.kanban_db import kanban_db_path


def admitted_session(mission, lease: dict) -> str | None:
    """Return a session only when the persisted task, run and admission agree.

    Older mission requests have no frozen board. A task-wide lease or an
    unadmitted run supplies no worker identity, even if it is the only lease.
    """
    task_id, lease_id = lease.get("task_id"), lease.get("lease_id")
    if not isinstance(task_id, str) or not isinstance(lease_id, str):
        return None
    prefix = f"kanban:{task_id}:"
    run_text = lease_id[len(prefix):] if lease_id.startswith(prefix) else ""
    if not run_text.isdecimal() or len(run_text) > 18:
        return None
    run_id = int(run_text)
    if run_id < 1:
        return None
    requests = [row for row in mission.task_requests.values()
                if isinstance(row, dict) and row.get("status") == "linked" and row.get("task_id") == task_id]
    if len(requests) != 1:
        return None
    spec = requests[0].get("spec")
    board = spec.get("board") if isinstance(spec, dict) else None
    if not isinstance(board, str) or not board:
        return None
    try:
        path = kanban_db_path(board=board)
    except (OSError, ValueError):
        return None
    if not Path(path).is_file():
        return None
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
            run = db.execute("SELECT task_id, profile FROM task_runs WHERE id=?", (run_id,)).fetchone()
            if run != (task_id, lease.get("worker_id")):
                return None
            rows = db.execute("SELECT payload FROM task_events WHERE task_id=? AND run_id=? "
                              "AND kind='owner_admitted' LIMIT 2", (task_id, run_id)).fetchall()
    except (OSError, sqlite3.Error):
        return None
    if len(rows) != 1:
        return None
    try:
        marker = json.loads(rows[0][0])
    except (TypeError, ValueError):
        return None
    expected = "kanban:" + json.dumps([board, task_id, run_id], separators=(",", ":"))
    session = marker.get("session_id") if isinstance(marker, dict) else None
    if not isinstance(marker, dict) or marker.get("request_id") != expected or not isinstance(session, str) or not session:
        return None
    return session
