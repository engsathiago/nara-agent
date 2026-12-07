"""Public-plugin-API bridge between Mission Control and Nara's canonical Kanban queue."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Callable

from plugins.mission_control.contracts import MissionStatus, TERMINAL_MISSION_STATUSES
from plugins.mission_control.profile_bridge import mission_creation_key
from plugins.mission_control.store import IdempotencyConflictError, MissionNotFoundError, MissionStore, MissionStoreError

logger = logging.getLogger(__name__)

DispatchTool = Callable[[str, dict[str, Any]], str]


def create_mission_task(
    store: MissionStore,
    dispatch_tool: DispatchTool,
    *,
    mission_id: str,
    request_key: str,
    title: str,
    assignee: str,
    body: str | None = None,
    board: str | None = None,
    priority: int = 0,
    parents: list[str] | None = None,
    goal_mode: bool = True,
    routing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist intent, idempotently create the canonical task, then link the observed result."""
    current = store.get(mission_id)
    if current is None:
        raise MissionNotFoundError(mission_id)
    # Freeze the board in the mission request. An omitted board otherwise follows
    # the mutable current-board selector, so a later Office read cannot identify
    # which board admitted the worker's run.
    if board is None:
        previous = current.task_requests.get(request_key, {}).get("spec", {})
        board = previous.get("board") if isinstance(previous, dict) else None
        if board is None:
            from nara_cli.kanban_provenance import current_board
            board = current_board()
    task_args = {
        "title": title,
        "assignee": assignee,
        "body": body,
        "board": board,
        "priority": priority,
        "parents": parents or [],
        "goal_mode": goal_mode,
        "idempotency_key": mission_creation_key(mission_id, request_key, assignee),
    }
    task_args = {key: value for key, value in task_args.items() if value is not None}
    spec = {**task_args, "routing": routing} if routing is not None else task_args
    mission = store.request_task(mission_id, request_key, spec)
    linked_task = mission.task_requests[request_key].get("task_id")
    if linked_task:
        return {"ok": True, "task_id": linked_task, "status": mission.task_states[linked_task]}

    raw = dispatch_tool("kanban_create", task_args)
    result = _created_task_result(raw)
    store.link_task(
        mission_id, request_key, str(result["task_id"]), str(result.get("status") or "unknown"),
    )
    return result


def _created_task_result(raw: str) -> dict[str, Any]:
    try:
        result = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise MissionStoreError("kanban_create returned a non-JSON result") from exc
    if not isinstance(result, dict) or not result.get("ok") or not result.get("task_id"):
        message = result.get("error") if isinstance(result, dict) else None
        raise MissionStoreError(f"kanban_create failed: {message or raw}")
    return result


def recover_pending_task_creations(
    store: MissionStore, dispatch_tool: DispatchTool, *, started_at: datetime,
    attempted: set[tuple[str, str]], limit: int = 20,
) -> dict[str, Any]:
    """Replay only requests that predate this gateway, once per process lifetime."""
    from nara_cli.profiles import profile_exists

    recovered: list[str] = []
    failed: list[dict[str, str]] = []
    for mission in store.list():
        if mission.status not in {MissionStatus.PLANNED, MissionStatus.RUNNING, MissionStatus.WAITING}:
            continue
        old_requests = {
            event.payload.get("request_key") for event in store.events(mission.mission_id)
            if event.event_type == "mission.task_requested"
            and datetime.fromisoformat(event.occurred_at) < started_at
        }
        for request_key, request in mission.task_requests.items():
            identity = (mission.mission_id, request_key)
            if request.get("task_id") or request_key not in old_requests or identity in attempted:
                continue
            spec = request.get("spec")
            if not isinstance(spec, dict):
                continue
            board, key, assignee = spec.get("board"), spec.get("idempotency_key"), spec.get("assignee")
            if (not isinstance(board, str) or not isinstance(key, str)
                    or not isinstance(assignee, str) or not profile_exists(assignee)):
                continue
            valid_keys = {
                f"mission:{mission.mission_id}:task:{request_key}",
                mission_creation_key(mission.mission_id, request_key, assignee),
            }
            if key not in valid_keys:
                continue
            if set(spec) - {"title", "assignee", "body", "board", "priority", "parents",
                             "goal_mode", "idempotency_key", "routing"}:
                continue
            args = {field: value for field, value in spec.items() if field != "routing"}
            if not isinstance(args.get("title"), str) or args.get("board") != board:
                continue
            if len(recovered) + len(failed) >= limit:
                return {"recovered": recovered, "failed": failed}
            attempted.add(identity)
            try:
                session_id = mission.goal_ref.get("session_id")
                if isinstance(session_id, str) and session_id:
                    args["session_id"] = session_id
                result = _created_task_result(dispatch_tool("kanban_create", args))
                store.link_task(mission.mission_id, request_key, str(result["task_id"]),
                                str(result.get("status") or "unknown"))
                recovered.append(str(result["task_id"]))
            except Exception as exc:
                logger.exception("Mission task recovery failed for %s/%s", mission.mission_id, request_key)
                failed.append({"mission_id": mission.mission_id, "request_key": request_key,
                               "reason": str(exc)})
    return {"recovered": recovered, "failed": failed}


def reconcile_created_tasks(store: MissionStore) -> list[str]:
    """Link a durable Kanban insert whose caller died before recording the link."""
    from nara_cli.kanban_provenance import task_by_creation_key

    linked = []
    for mission in store.list():
        if mission.status not in {MissionStatus.PLANNED, MissionStatus.RUNNING, MissionStatus.WAITING}:
            continue
        for request_key, request in mission.task_requests.items():
            if request.get("task_id"):
                continue
            spec = request.get("spec", {})
            board = spec.get("board")
            key = spec.get("idempotency_key")
            valid_keys = {
                f"mission:{mission.mission_id}:task:{request_key}",
                mission_creation_key(mission.mission_id, request_key, spec.get("assignee", "")),
            }
            if not isinstance(board, str) or key not in valid_keys:
                continue
            task = task_by_creation_key(board, key)
            if task is None:
                continue
            task_id, status = task
            try:
                store.link_task(mission.mission_id, request_key, task_id, status)
            except IdempotencyConflictError:
                # The original caller may have linked the same task with an older status.
                current = store.get(mission.mission_id)
                if current.task_requests[request_key].get("task_id") != task_id:
                    raise
            else:
                linked.append(task_id)
    return linked


def reconcile_task_statuses(store: MissionStore) -> list[str]:
    """Project canonical board results into missions owned by this profile.

    The Kanban board is shared across profiles, while Mission Store is not. A
    task's worker may therefore finish in a different profile, where the local
    completion hook cannot update this mission. Only the owning profile's
    housekeeping reads its own requests and applies an exact board/key/task
    match; the worker never opens the owner's Mission Store.
    """
    from nara_cli.kanban_provenance import task_by_creation_key

    changed = []
    for mission in store.list():
        if mission.status in TERMINAL_MISSION_STATUSES:
            continue
        for request in mission.task_requests.values():
            task_id = request.get("task_id")
            spec = request.get("spec", {})
            if not task_id or not isinstance(spec, dict):
                continue
            board, key = spec.get("board"), spec.get("idempotency_key")
            if not isinstance(board, str) or not isinstance(key, str):
                continue
            observed = task_by_creation_key(board, key)
            if observed is None or observed[0] != task_id:
                continue
            status = observed[1]
            if status == mission.task_states.get(task_id):
                continue
            store.record_task_status(
                task_id, status,
                idempotency_key=f"kanban-reconcile:{task_id}:{mission.version}:{status}",
            )
            changed.append(task_id)
    return changed


def sync_task_status(
    *, task_id: str, status: str, run_id: int | None = None, store: MissionStore | None = None,
) -> None:
    active_store = store or MissionStore.open_default()
    suffix = str(run_id) if run_id is not None else "no-run"
    active_store.record_task_status(
        task_id, status, idempotency_key=f"kanban:{task_id}:{suffix}:{status}",
    )
