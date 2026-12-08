"""Read-only proof that one Kanban lease ran in one gateway session."""

from __future__ import annotations

from nara_cli.kanban_provenance import admitted_run_session
from plugins.mission_control.store import valid_context_grant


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
    return admitted_run_session(board, task_id, run_id, lease.get("worker_id"))


def admitted_context_grant(mission, lease: dict, session_id: str | None) -> dict | None:
    """Expose only the fingerprint of the policy for one proven Kanban run."""
    if not session_id:
        return None
    task_id, lease_id, profile = lease.get("task_id"), lease.get("lease_id"), lease.get("worker_id")
    prefix = f"kanban:{task_id}:"
    run_text = lease_id[len(prefix):] if isinstance(lease_id, str) and lease_id.startswith(prefix) else ""
    if not run_text.isdecimal() or len(run_text) > 18:
        return None
    matches = [row for row in mission.run_admissions.values()
               if row.get("task_id") == task_id and row.get("run_id") == int(run_text)
               and row.get("profile") == profile]
    if len(matches) != 1:
        return None
    grant = matches[0].get("context_grant")
    if not isinstance(grant, dict):
        return None
    if not valid_context_grant(grant):
        return None
    return {"source": "kanban-policy-v1", "sha256": grant["sha256"], "size_bytes": grant["size_bytes"]}
