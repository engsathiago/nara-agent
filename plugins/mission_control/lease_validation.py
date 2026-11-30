"""Write-time lease checks; historical event replay remains unchanged."""

from plugins.mission_control.contracts import LeaseStatus, Mission, WorkerLease, load_contract


def validate_lease_write(current: Mission, lease: WorkerLease, expected: WorkerLease | None) -> None:
    from plugins.mission_control.store import MissionStoreError, MissionVersionConflictError

    previous = current.leases.get(lease.lease_id)
    if previous != (expected.to_dict() if expected else None):
        raise MissionVersionConflictError(f"worker lease changed: {lease.lease_id}")
    if expected and (lease.task_id, lease.worker_id, lease.claimed_at) != (
        expected.task_id, expected.worker_id, expected.claimed_at,
    ):
        raise MissionStoreError("worker lease identity cannot change")
    live = {LeaseStatus.CLAIMED, LeaseStatus.ACTIVE}
    if expected and expected.status not in live and lease.status in live:
        raise MissionStoreError("terminal worker lease cannot become active")
    if lease.status in live:
        for payload in current.leases.values():
            other = load_contract(payload)
            if (isinstance(other, WorkerLease) and other.lease_id != lease.lease_id
                    and other.task_id == lease.task_id and other.status in live):
                raise MissionStoreError(
                    f"task {lease.task_id} already has active lease {other.lease_id}")
