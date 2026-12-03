"""Published, read-only Kanban provenance for in-process plugins.

The board and run DB remain owned by Kanban. Plugins can ask for the current
board at task creation, or resolve the session admitted for a specific run;
neither operation creates or mutates a board.
"""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from nara_cli import kanban_db


def current_board() -> str:
    """Return the active board slug so a caller can freeze it in durable intent."""
    return kanban_db.get_current_board()


def admitted_run_session(board: str, task_id: str, run_id: int, profile: str) -> str | None:
    """Return the gateway session only when one exact Kanban admission agrees.

    A missing board/run, changed assignee, malformed marker or duplicate
    admission returns ``None``. This never creates a database or guesses from
    the current board selector.
    """
    if (not isinstance(board, str) or not board or not isinstance(task_id, str) or not task_id
            or type(run_id) is not int or run_id < 1 or not isinstance(profile, str) or not profile):
        return None
    try:
        path = kanban_db.kanban_db_path(board=board)
    except (OSError, ValueError):
        return None
    if not Path(path).is_file():
        return None
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
            run = db.execute("SELECT task_id, profile FROM task_runs WHERE id=?", (run_id,)).fetchone()
            if run != (task_id, profile):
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
