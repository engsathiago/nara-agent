"""Published operator seam for Kanban task assignment and active-run control.

The caller supplies the board and the task's observed assignee. A live claim or
an assignment changed since the observation refuses the write.
"""

from __future__ import annotations

from contextlib import closing
from typing import Any

from nara_cli import kanban_db
from nara_cli import kanban_db_connect
from nara_cli.kanban_db_operator import (
    has_unconfirmed_operator_stop,
    reassign_unclaimed_task,
    stop_claimed_run,
)
from nara_cli.profiles import normalize_profile_name, validate_profile_name


def available_profiles() -> list[str]:
    """Profiles that exist on disk and can receive a Kanban task."""
    return kanban_db.list_profiles_on_disk()


def _open_board(board: str) -> bool:
    try:
        if not kanban_db.board_exists(board):
            return False
        if board != kanban_db.DEFAULT_BOARD and kanban_db.read_board_metadata(board).get("archived"):
            return False
        return kanban_db.kanban_db_path(board=board).is_file()
    except ValueError:
        return False


def task_assignment(board: str, task_id: str) -> dict[str, Any] | None:
    """Read an existing board's task without creating a missing board or DB."""
    if not isinstance(board, str) or not board or not isinstance(task_id, str) or not task_id:
        return None
    if not _open_board(board):
        return None
    with closing(kanban_db_connect.connect(board=board)) as conn:
        task = kanban_db.get_task(conn, task_id)
        if task is None:
            return None
        return {"status": task.status, "assignee": task.assignee,
                **({"current_run_id": task.current_run_id} if task.current_run_id is not None else {}),
                "reassignable": task.status in {"todo", "ready", "blocked"}
                and task.claim_lock is None and task.current_run_id is None
                and not has_unconfirmed_operator_stop(conn, task_id)}


def reassign_queued_task(board: str, task_id: str, profile: str, *, expected_assignee: str | None) -> bool:
    """Reassign only an existing, unclaimed task to an existing profile."""
    if not isinstance(board, str) or not board or not isinstance(task_id, str) or not task_id:
        raise ValueError("board and task_id are required")
    profile = normalize_profile_name(profile)
    validate_profile_name(profile)
    if profile not in available_profiles():
        raise ValueError(f"profile {profile!r} does not exist")
    if expected_assignee is not None:
        expected_assignee = normalize_profile_name(expected_assignee)
    if not _open_board(board):
        return False
    with closing(kanban_db_connect.connect(board=board)) as conn:
        return reassign_unclaimed_task(
            conn, task_id, profile, expected_assignee=expected_assignee, board=board,
        )


def stop_active_task(board: str, task_id: str, *, expected_run_id: int) -> dict[str, Any] | None:
    """Stop a fingerprinted, host-local Kanban run and park its task for review."""
    if not isinstance(board, str) or not board or not isinstance(task_id, str) or not task_id:
        raise ValueError("board and task_id are required")
    if not isinstance(expected_run_id, int) or expected_run_id <= 0:
        raise ValueError("expected_run_id must be positive")
    if not _open_board(board):
        return None
    with closing(kanban_db_connect.connect(board=board)) as conn:
        return stop_claimed_run(conn, task_id, expected_run_id=expected_run_id, board=board)
