"""Published, read-only Kanban provenance for in-process plugins.

The board and run DB remain owned by Kanban. Plugins can ask for the current
board at task creation, find a task by its exact creation key, or resolve
the session admitted for a specific run. They can also identify the card owned
by the current worker. These operations do not mutate a board.
"""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from nara_cli import kanban_db


def owned_task_id() -> str:
    """Return this worker's owned card ID, or an empty string outside its scope."""
    from agent.delegation_context import owned_kanban_task

    return owned_kanban_task()


def current_board() -> str:
    """Return the active board slug so a caller can freeze it in durable intent."""
    return kanban_db.get_current_board()


def task_by_creation_key(board: str, key: str) -> tuple[str, str] | None:
    """Return the ID and status of one exact non-archived task on the named board."""
    if not board or not key:
        return None
    try:
        path = Path(kanban_db.kanban_db_path(board=board))
        if not path.is_file():
            return None
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            tasks = db.execute(
                "SELECT id, status FROM tasks WHERE idempotency_key = ? AND status != 'archived' LIMIT 2",
                (key,),
            ).fetchall()
    except (OSError, ValueError, sqlite3.Error):
        return None
    return tasks[0] if len(tasks) == 1 else None


def task_binding(board: str, task_id: str) -> dict[str, str] | None:
    """Read one card's immutable mission key and current assigned profile.

    A plugin may use this only as provenance to compare with its own durable
    request. The board alone does not authorize a mission run.
    """
    if not isinstance(board, str) or not board or not isinstance(task_id, str) or not task_id:
        return None
    try:
        path = Path(kanban_db.kanban_db_path(board=board))
        if not path.is_file():
            return None
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute(
                "SELECT id, status, assignee, idempotency_key FROM tasks "
                "WHERE id = ? AND status != 'archived' LIMIT 2", (task_id,),
            ).fetchall()
    except (OSError, ValueError, sqlite3.Error):
        return None
    if len(rows) != 1:
        return None
    row = rows[0]
    return {"task_id": row[0], "status": row[1], "assignee": row[2],
            "creation_key": row[3]}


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
