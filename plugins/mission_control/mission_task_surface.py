"""Chat task creation through the durable Mission Control to Kanban bridge."""

from __future__ import annotations

import hashlib
from typing import Any, Callable

from plugins.mission_control.contracts import MissionStatus
from plugins.mission_control.kanban_bridge import create_mission_task
from plugins.mission_control.store import MissionStore, MissionStoreError


MISSION_TASK_ADD_SCHEMA = {
    "name": "nara_mission_task_add",
    "description": (
        "Add an executable Kanban task to the running mission in this conversation. "
        "Adicionar tarefa executável à missão ativa desta conversa. "
        "The task is durably requested before Kanban creation and assigned to a named profile. "
        "The assignee must be an existing profile; an unknown name is refused before any task is stored. "
        "Adding a task does not mean its work is complete."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "minLength": 1, "maxLength": 200},
            "assignee": {"type": "string", "minLength": 1, "maxLength": 100},
            "body": {"type": "string", "maxLength": 10000},
            "parents": {"type": "array", "maxItems": 16,
                        "items": {"type": "string", "minLength": 1, "maxLength": 128}},
        },
        "required": ["title", "assignee", "body"],
        "additionalProperties": False,
    },
}


def add_mission_task_tool(
    title: str, assignee: str, body: str, *, session_id: str = "", tool_call_id: str = "",
    parents: list[str] | None = None, dispatch_tool: Callable[[str, dict[str, Any]], str],
) -> dict[str, Any]:
    """Only the runtime's bound mission can receive the task; a retry keeps its request key."""
    session_id, tool_call_id = str(session_id or "").strip(), str(tool_call_id or "").strip()
    if not session_id or not tool_call_id or len(session_id) > 256 or len(tool_call_id) > 256:
        return {"status": "refused", "reason": "runtime session_id and tool_call_id are required"}
    if (not isinstance(title, str) or not 0 < len(title.strip()) <= 200
            or not isinstance(assignee, str) or not 0 < len(assignee.strip()) <= 100
            or not isinstance(body, str) or not 0 < len(body.strip()) <= 10000):
        return {"status": "refused", "reason": "title, assignee, and body are required"}
    if (parents is not None and (not isinstance(parents, list) or len(parents) > 16
                                 or any(not isinstance(item, str) or not 0 < len(item) <= 128
                                        for item in parents))):
        return {"status": "refused", "reason": "parents must be task IDs"}
    from nara_cli.profiles import list_profile_names, profile_exists

    assignee = assignee.strip()
    if not profile_exists(assignee):
        return {"status": "refused", "reason": "assignee profile does not exist",
                "available_profiles": list_profile_names()[:16]}
    store = MissionStore.open_default()
    missions = [mission for mission in store.list(status=MissionStatus.RUNNING)
                if mission.goal_ref.get("session_id") == session_id]
    if len(missions) != 1:
        return {"status": "refused", "reason": "session must have one running mission"}
    mission = missions[0]
    if any(parent not in mission.task_states for parent in parents or []):
        return {"status": "refused", "reason": "parent task is not linked to this mission",
                "mission_id": mission.mission_id}
    request_key = "chat:" + hashlib.sha256(f"{session_id}\0{tool_call_id}".encode()).hexdigest()[:24]
    try:
        task = create_mission_task(
            store, dispatch_tool, mission_id=mission.mission_id, request_key=request_key,
            title=title.strip(), assignee=assignee, body=body.strip(), parents=parents,
        )
    except MissionStoreError as exc:
        current = store.get(mission.mission_id)
        request = current.task_requests.get(request_key) if current else None
        return {"status": "reconcile_required" if request else "refused", "reason": str(exc),
                "mission_id": mission.mission_id, "request_key": request_key}
    return {"status": "linked", "mission_id": mission.mission_id,
            "request_key": request_key, "task_id": task["task_id"],
            "task_status": task.get("status") or "unknown"}
