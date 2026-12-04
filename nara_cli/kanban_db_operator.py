"""Atomic Kanban assignment and run controls for operator surfaces."""

from __future__ import annotations

import sqlite3
from typing import Any, Optional

from nara_cli import kanban_db as _kb
from nara_cli import kanban_db_dispatch as _dispatch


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
