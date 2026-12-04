"""Finish Office stop leases after the Kanban terminal-worker reaper confirms exit."""

from __future__ import annotations

from nara_cli import kanban_db as kb
from nara_cli import kanban_db_connect

from plugins.mission_control.contracts import LeaseStatus
from plugins.mission_control.store import MissionStore, MissionStoreError
from plugins.mission_control.workers import WorkerLeaseService


def reconcile_operator_stops(*, board: str | None = None, dry_run: bool = False,
                             store: MissionStore | None = None, **_: object) -> int:
    """Acknowledge only stopped runs whose fingerprinted worker is gone.

    The mission write happens before the Kanban acknowledgment. A crash between
    them replays the idempotent lease release on the next dispatcher tick.
    """
    if dry_run or not board:
        return 0
    reconciled = 0
    with kanban_db_connect.connect_closing(board=board) as conn:
        rows = conn.execute(
            "SELECT r.id, r.task_id FROM task_runs AS r "
            "WHERE r.status = 'operator_stopped' AND r.worker_pid IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM task_events AS e "
            "WHERE e.task_id = r.task_id AND e.run_id = r.id "
            "AND e.kind = 'operator_stop_lease_reconciled') "
            "ORDER BY r.id DESC LIMIT 100",
        ).fetchall()
        if not rows:
            return 0
        missions = store or MissionStore.open_default()
        leases = WorkerLeaseService(missions)
        for row in rows:
            mission = missions.mission_for_task(row["task_id"])
            if mission is None:
                continue
            lease_id = f"kanban:{row['task_id']}:{row['id']}"
            try:
                lease = leases.get(mission.mission_id, lease_id)
                if lease.status in {LeaseStatus.ACTIVE, LeaseStatus.CLAIMED}:
                    lease = leases.release(mission.mission_id, lease_id, status=LeaseStatus.CANCELLED)
            except MissionStoreError:
                continue
            with kb.write_txn(conn):
                already_done = conn.execute(
                    "SELECT 1 FROM task_events WHERE task_id = ? AND run_id = ? "
                    "AND kind = 'operator_stop_lease_reconciled' LIMIT 1",
                    (row["task_id"], row["id"]),
                ).fetchone()
                if already_done is None:
                    kb._append_event(conn, row["task_id"], "operator_stop_lease_reconciled",
                                     {"lease_id": lease_id, "status": lease.status.value}, run_id=row["id"])
                    reconciled += 1
    return reconciled
