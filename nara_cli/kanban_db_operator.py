"""Atomic Kanban assignment and run controls for operator surfaces."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any, Optional

from nara_cli import kanban_db as _kb
from nara_cli import kanban_db_dispatch as _dispatch


_OFFICE_AUTHOR = "office:operator"


def post_run_message(conn: sqlite3.Connection, task_id: str, *, run_id: int, profile: str,
                     session_id: str, request_id: str, body: str,
                     allow_new: bool = True) -> dict[str, Any] | None:
    """Record one operator note against the exact admitted run, with durable replay."""
    digest = hashlib.sha256(body.encode()).hexdigest()
    with _kb.write_txn(conn):
        existing = conn.execute(
            "SELECT payload FROM task_events WHERE task_id=? AND kind='office_message' "
            "AND json_extract(payload, '$.request_id')=? LIMIT 2", (task_id, request_id),
        ).fetchall()
        if existing:
            if len(existing) != 1:
                raise ValueError("ambiguous Office message request")
            row = json.loads(existing[0][0])
            if (row.get("run_id") != run_id or row.get("profile") != profile
                    or row.get("session_id") != session_id or row.get("sha256") != digest):
                raise ValueError("Office message request changed")
            status = ("accepted" if row["comment_id"] in accepted_run_message_ids(conn, task_id, run_id=run_id)
                      else "recorded")
            return {"comment_id": row["comment_id"], "status": status, "replayed": True}
        if not allow_new:
            return None
        task = _kb.get_task(conn, task_id)
        run = conn.execute("SELECT task_id, profile, status FROM task_runs WHERE id=?", (run_id,)).fetchone()
        marker = conn.execute(
            "SELECT payload FROM task_events WHERE task_id=? AND run_id=? "
            "AND kind='owner_admitted' LIMIT 2", (task_id, run_id),
        ).fetchall()
        try:
            admitted = json.loads(marker[0][0]) if len(marker) == 1 else None
        except (ValueError, TypeError):
            admitted = None
        if (task is None or task.status != "running" or task.current_run_id != run_id
                or task.assignee != profile or not task.claim_lock or run is None
                or tuple(run) != (task_id, profile, "running") or len(marker) != 1
                or not isinstance(admitted, dict) or admitted.get("session_id") != session_id):
            return None
        comment_id = _kb.add_comment(conn, task_id, _OFFICE_AUTHOR, body)
        _kb._append_event(conn, task_id, "office_message", {
            "request_id": request_id, "run_id": run_id, "profile": profile,
            "session_id": session_id, "comment_id": comment_id, "sha256": digest,
        }, run_id=run_id)
    return {"comment_id": comment_id, "status": "recorded", "replayed": False}


def accept_run_messages(conn: sqlite3.Connection, task_id: str, *, run_id: int,
                        comment_ids: list[int]) -> int:
    """Receipt only Office notes accepted by this run's live steer channel."""
    accepted = 0
    with _kb.write_txn(conn):
        task = _kb.get_task(conn, task_id)
        run = conn.execute("SELECT task_id, status FROM task_runs WHERE id=?", (run_id,)).fetchone()
        if (task is None or task.status != "running" or task.current_run_id != run_id
                or run is None or tuple(run) != (task_id, "running")):
            return 0
        for comment_id in dict.fromkeys(comment_ids):
            if type(comment_id) is not int or comment_id < 1:
                continue
            note = conn.execute(
                "SELECT 1 FROM task_comments c JOIN task_events e ON e.task_id=c.task_id "
                "AND json_extract(e.payload, '$.comment_id')=c.id "
                "WHERE c.task_id=? AND c.id=? AND c.author=? AND e.run_id=? "
                "AND e.kind='office_message' LIMIT 1",
                (task_id, comment_id, _OFFICE_AUTHOR, run_id),
            ).fetchone()
            if note is None or conn.execute(
                "SELECT 1 FROM task_events WHERE task_id=? AND run_id=? "
                "AND kind='office_message_accepted' "
                "AND json_extract(payload, '$.comment_id')=? LIMIT 1",
                (task_id, run_id, comment_id),
            ).fetchone():
                continue
            _kb._append_event(conn, task_id, "office_message_accepted",
                              {"comment_id": comment_id}, run_id=run_id)
            accepted += 1
    return accepted


def accepted_run_message_ids(conn: sqlite3.Connection, task_id: str, *, run_id: int) -> set[int]:
    rows = conn.execute(
        "SELECT json_extract(payload, '$.comment_id') FROM task_events "
        "WHERE task_id=? AND run_id=? AND kind='office_message_accepted'",
        (task_id, run_id),
    ).fetchall()
    return {row[0] for row in rows if type(row[0]) is int}


def run_messages(conn: sqlite3.Connection, task_id: str, *, run_id: int, profile: str) -> list | None:
    """Bounded thread; archived replies need an exact run event, never a time guess."""
    task = _kb.get_task(conn, task_id)
    run = conn.execute("SELECT task_id, profile FROM task_runs WHERE id=?", (run_id,)).fetchone()
    if task is None or run is None or tuple(run) != (task_id, profile):
        return None
    first = conn.execute(
        "SELECT json_extract(payload, '$.comment_id') FROM task_events "
        "WHERE task_id=? AND run_id=? AND kind='office_message' ORDER BY id ASC LIMIT 1",
        (task_id, run_id),
    ).fetchone()
    if first is None or type(first[0]) is not int:
        return []
    if task.status == "running" and task.current_run_id == run_id:
        # Older workers have no comment_run event. The current run has no later
        # attempt to leak from, so retain those replies while it is live.
        rows = conn.execute(
            "SELECT id, task_id, author, body, created_at FROM task_comments "
            "WHERE task_id=? AND id>=? AND author IN (?, ?) ORDER BY id DESC LIMIT 30",
            (task_id, first[0], _OFFICE_AUTHOR, profile),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT c.id, c.task_id, c.author, c.body, c.created_at FROM task_comments c "
            "JOIN task_events e ON e.task_id=c.task_id "
            "AND json_extract(e.payload, '$.comment_id')=c.id "
            "WHERE c.task_id=? AND c.id>=? AND e.run_id=? "
            "AND ((e.kind='office_message' AND c.author=?) "
            "OR (e.kind='comment_run' AND c.author=?)) "
            "ORDER BY c.id DESC LIMIT 30",
            (task_id, first[0], run_id, _OFFICE_AUTHOR, profile),
        ).fetchall()
    return [_kb.Comment.from_row(row) for row in reversed(rows)]


def has_unconfirmed_operator_stop(conn: sqlite3.Connection, task_id: str) -> bool:
    """Whether a stopped run still has worker identity and no verified exit receipt."""
    return conn.execute(
        "SELECT 1 FROM task_runs AS r WHERE r.task_id = ? "
        "AND r.status = 'operator_stopped' AND r.worker_pid IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM task_events AS e WHERE e.task_id = r.task_id "
        "AND e.run_id = r.id AND e.kind = 'operator_stop_termination' "
        "AND json_extract(e.payload, '$.terminated') = 1) LIMIT 1",
        (task_id,),
    ).fetchone() is not None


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
                or row["assignee"] != expected_assignee
                or has_unconfirmed_operator_stop(conn, task_id)):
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


def stop_claimed_run(
    conn: sqlite3.Connection, task_id: str, *, expected_run_id: int, board: str,
) -> dict[str, Any] | None:
    """Stop exactly one host-local, fingerprinted run and park its card for an operator.

    The committed run/status transition precedes signalling. A worker that tries
    to publish a verdict after that transition loses its run fence; the dispatcher
    cannot claim the sticky blocked card while termination is in progress.
    """
    with _kb.write_txn(conn):
        row = conn.execute(
            "SELECT status, current_run_id, claim_lock, worker_pid, worker_started_at "
            "FROM tasks WHERE id = ?", (task_id,),
        ).fetchone()
        if (row is None or row["status"] != "running"
                or row["current_run_id"] != expected_run_id):
            return None
        lock, pid, fingerprint = row["claim_lock"], row["worker_pid"], row["worker_started_at"]
        if (not lock or not lock.startswith(_kb._host_prefix()) or not pid or pid == _dispatch.os.getpid()
                or not isinstance(fingerprint, str) or "|" not in fingerprint
                or not _dispatch._worker_alive(pid, fingerprint)):
            return None
        changed = conn.execute(
            "UPDATE tasks SET status = 'blocked', block_kind = 'needs_input', "
            "block_recurrences = 1, claim_lock = NULL, claim_expires = NULL, "
            "worker_pid = NULL, worker_started_at = NULL "
            "WHERE id = ? AND status = 'running' AND current_run_id = ? AND claim_lock = ? "
            "AND worker_pid = ? AND worker_started_at = ?",
            (task_id, expected_run_id, lock, pid, fingerprint),
        ).rowcount
        if changed != 1:
            return None
        run_id = _kb._end_run(
            conn, task_id, outcome="operator_stopped", status="operator_stopped",
            summary="stopped by operator", metadata={"actor": "operator"},
        )
        _kb._append_event(conn, task_id, "operator_stopped", {
            "actor": "operator", "worker_pid": pid,
        }, run_id=run_id)
    termination = _dispatch._terminate_reclaimed_worker(pid, lock, started_at=fingerprint)
    with _kb.write_txn(conn):
        _kb._append_event(conn, task_id, "operator_stop_termination", termination, run_id=run_id)
    _kb.notify_task_updated(conn, task_id, ("status",), board=board)
    return {"run_id": run_id, "terminated": termination["terminated"],
            "termination_attempted": termination["termination_attempted"]}
