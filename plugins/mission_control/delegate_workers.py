"""Observe delegate executions without scheduling a second task in Kanban."""

from dataclasses import replace

from plugins.mission_control.contracts import LeaseStatus, TERMINAL_MISSION_STATUSES
from plugins.mission_control.store import IdempotencyConflictError, MissionStore, MissionStoreError, MissionVersionConflictError
from plugins.mission_control.workers import WorkerLeaseService


def project_observation(current, lease, observation):
    """Project the task and lease in one committed mission event, including during reconstruction."""
    task = lease.task_id
    state = observation["state"]
    requests = current.task_requests
    if "spec" in observation:
        spec = observation["spec"]
        parent_request = requests.get(spec.get("parent_worker_id"), {}).get("spec", {})
        owner_session = (parent_request.get("child_session_id") if spec.get("parent_worker_id")
                         else current.goal_ref.get("session_id"))
        if (task in current.task_states or current.status in TERMINAL_MISSION_STATUSES
                or owner_session != spec["parent_session_id"]):
            raise MissionStoreError("Delegate task no longer has an available mission binding")
        requests = {**requests, task: {"status": "linked", "task_id": task, "spec": spec}}
    elif current.task_states.get(task) != "running":
        raise MissionStoreError("Delegate task has no running execution")
    return replace(current, task_requests=requests, task_states={**current.task_states, task: state})


def _owner(missions, parent_session_id, parent_worker_id):
    if parent_worker_id:
        parent = missions.mission_for_task(parent_worker_id)
        if parent and parent.status not in TERMINAL_MISSION_STATUSES:
            spec = parent.task_requests.get(parent_worker_id, {}).get("spec", {})
            if spec.get("child_session_id") == parent_session_id:
                return parent
        return None
    matches = [m for m in missions.list() if m.status not in TERMINAL_MISSION_STATUSES
               and m.goal_ref.get("session_id") == parent_session_id]
    return matches[0] if len(matches) == 1 else None


def _observe_delegate_worker(*, phase, parent_session_id, child_session_id, worker_id, worker_kind,
                            status=None, model=None, provider=None, parent_worker_id=None, **_):
    if not parent_session_id or not worker_id:
        return
    missions = MissionStore.open_default()
    task_id = worker_id  # Conventional run_conversation(task_id=subagent_id); scoped grant execution ID.
    lease_id = f"delegate:{worker_id}"
    mission = missions.mission_for_task(task_id)
    leases = WorkerLeaseService(missions)
    spec = {"source": worker_kind, "parent_session_id": parent_session_id, "worker_id": worker_id,
            "child_session_id": child_session_id, "parent_worker_id": parent_worker_id}
    if mission and mission.task_requests.get(task_id, {}).get("spec") != spec:
        return  # An unrelated canonical task already owns this ID.
    if phase == "start":
        mission = mission or _owner(missions, parent_session_id, parent_worker_id)
        if mission is None or mission.status in TERMINAL_MISSION_STATUSES:
            return
        # Late or repeated delivery cannot reopen an already terminal lease.
        if lease_id in mission.leases:
            return
        leases.claim(mission.mission_id, task_id, worker_id, lease_id=lease_id, model=model, provider=provider,
                     delegate_spec=spec)
        return
    if mission is None or lease_id not in mission.leases:
        return
    if phase == "heartbeat":
        if mission.leases[lease_id]["status"] == LeaseStatus.ACTIVE.value:
            try:
                leases.heartbeat(mission.mission_id, lease_id)
            except MissionVersionConflictError:
                pass  # A terminal transition won the race.
        return
    if phase != "stop" or mission.task_states.get(task_id) != "running":
        return
    task_status = {"completed": "done", "interrupted": "cancelled", "cancelled": "cancelled",
                   "failed": "failed", "error": "failed", "timeout": "timeout",
                   "incomplete": "incomplete"}.get(status, "unknown")
    terminal = LeaseStatus.CANCELLED if task_status == "cancelled" else LeaseStatus.RELEASED
    for attempt in range(3):
        try:
            leases.release(mission.mission_id, lease_id, status=terminal, delegate_status=task_status)
            return
        except (MissionVersionConflictError, IdempotencyConflictError):
            # release rereads the canonical lease on every attempt. A concurrent terminal
            # receipt is already final; a heartbeat can only move the expected version.
            if attempt == 2:
                raise


def observe_delegate_worker(**kwargs):
    """Keep execution state and independent evaluation distinct; neither replaces the other."""
    _observe_delegate_worker(**kwargs)
    execution = kwargs.get('execution') or {}
    if kwargs.get('phase') == 'stop' and execution.get('runtime', {}).get('workspace_execution') is not None:
        from plugins.mission_control.workspace_observation import acknowledge_workspace_stop
        return acknowledge_workspace_stop(**kwargs)
    from plugins.mission_control.worker_outcomes import observe_outcome_safely
    observe_outcome_safely(**kwargs)
