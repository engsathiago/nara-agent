"""Chat task creation through the durable Mission Control to Kanban bridge."""

from __future__ import annotations

import hashlib
import re
from typing import Any, Callable

from plugins.mission_control.contracts import MissionStatus
from plugins.mission_control.kanban_bridge import create_mission_task
from plugins.mission_control.mission_task_routing import select_task_profile
from plugins.mission_control.store import MissionStore, MissionStoreError


MISSION_TASK_ADD_SCHEMA = {
    "name": "nara_mission_task_add",
    "description": (
        "Add an executable Kanban task to the running mission in this conversation. "
        "Adicionar tarefa executável à missão ativa desta conversa. "
        "Omit assignee for automatic selection among eligible existing Kanban profiles. "
        "Set assignee only when a specific profile was requested. "
        "Explain the selected assignee, the routing reason, and the configured model when returned. "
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
        "required": ["title", "body"],
        "additionalProperties": False,
    },
}

# Delimit the literal explicitly: an unquoted sentence could contain a second request.
_DIRECT_REPORT_TASK = re.compile(
    r'adicione uma tarefa à missão para (?P<body>(?P<title>gravar o relatório em '
    r'"/(?:[\w-]+(?:[. ][\w-]+)*/)*[\w-]+(?:[. ][\w-]+)*")\. '
    r'o conteúdo deve ser exatamente "[^"\x00-\x1f\x7f]+"\.?)',
    re.IGNORECASE,
)


def direct_report_task_arguments(text: str | None) -> dict[str, str] | None:
    if not isinstance(text, str) or len(text) > 10000:
        return None
    match = _DIRECT_REPORT_TASK.fullmatch(text.strip())
    if match is None or len(match["title"]) > 200:
        return None
    # Keep the full requested instruction, including capitalization and punctuation.
    return {"title": match["title"], "body": match["body"]}


def add_mission_task_tool(
    title: str, assignee: str | None, body: str, *, session_id: str = "", tool_call_id: str = "",
    user_task: str | None = None,
    parents: list[str] | None = None, dispatch_tool: Callable[[str, dict[str, Any]], str],
    list_worker_profiles: Callable[[], list[dict[str, Any]]],
) -> dict[str, Any]:
    """Only the runtime's bound mission can receive the task; a retry keeps its request key."""
    session_id, tool_call_id = str(session_id or "").strip(), str(tool_call_id or "").strip()
    if not session_id or not tool_call_id or len(session_id) > 256 or len(tool_call_id) > 256:
        return {"status": "refused", "reason": "runtime session_id and tool_call_id are required"}
    if (not isinstance(title, str) or not 0 < len(title.strip()) <= 200
            or not isinstance(body, str) or not 0 < len(body.strip()) <= 10000):
        return {"status": "refused", "reason": "title and body are required"}
    if assignee is not None and (not isinstance(assignee, str) or not 0 < len(assignee.strip()) <= 100):
        return {"status": "refused", "reason": "assignee must be a profile name or omitted"}
    if (parents is not None and (not isinstance(parents, list) or len(parents) > 16
                                 or any(not isinstance(item, str) or not 0 < len(item) <= 128
                                        for item in parents))):
        return {"status": "refused", "reason": "parents must be task IDs"}
    direct = tool_call_id.startswith("pre-llm:")
    if direct and (assignee is not None or parents
                   or direct_report_task_arguments(user_task) != {"title": title, "body": body}):
        return {"status": "refused", "reason": "direct task must match the original report request"}
    store = MissionStore.open_default()
    bound = [mission for mission in store.list(status=None if direct else MissionStatus.RUNNING)
             if mission.goal_ref.get("session_id") == session_id]
    missions = [mission for mission in bound if mission.status is MissionStatus.RUNNING]
    if len(missions) != 1:
        return {"status": "refused", "reason": "session must have one running mission"}
    mission = missions[0]
    if any(parent not in mission.task_states for parent in parents or []):
        return {"status": "refused", "reason": "parent task is not linked to this mission",
                "mission_id": mission.mission_id}
    request_key = "chat:" + hashlib.sha256(f"{session_id}\0{tool_call_id}".encode()).hexdigest()[:24]
    if direct and any(prior.mission_id != mission.mission_id and request_key in prior.task_requests
                      for prior in bound):
        return {"status": "refused", "reason": "this input already requested a task in a previous mission"}
    return _route_and_create(store, dispatch_tool, mission, request_key, title, body, assignee, parents,
                             list_worker_profiles)


def _route_and_create(store, dispatch_tool, mission, request_key, title, body, assignee, parents, list_worker_profiles):
    assignee = assignee.strip().lower() if assignee is not None else None
    previous = mission.task_requests.get(request_key)
    pending = not previous or not previous.get("task_id")
    roster = {profile["name"]: profile for profile in list_worker_profiles()} if pending else {}
    if assignee is not None and previous is None and assignee not in roster:
        return {"status": "refused", "reason": "assignee profile does not exist",
                "available_profiles": list(roster)[:16]}
    try:
        assigned, routing = _assignment(previous, title, body, assignee, roster)
        if pending and assigned not in roster:
            raise MissionStoreError("the selected assignee profile no longer exists")
        task = create_mission_task(
            store, dispatch_tool, mission_id=mission.mission_id, request_key=request_key,
            title=title.strip(), assignee=assigned, body=body.strip(), parents=parents, routing=routing,
        )
    except MissionStoreError as exc:
        current = store.get(mission.mission_id)
        request = current.task_requests.get(request_key) if current else None
        return {"status": "reconcile_required" if request else "refused", "reason": str(exc),
                "mission_id": mission.mission_id, "request_key": request_key}
    return {"status": "linked", "mission_id": mission.mission_id,
            "request_key": request_key, "task_id": task["task_id"],
            "task_status": task.get("status") or "unknown", "assignee": assigned, "routing": routing}


def _assignment(previous: dict | None, title: str, body: str, assignee: str | None,
                roster: dict) -> tuple[str, dict | None]:
    if previous is None:
        routing = select_task_profile(title, body, assignee, roster)
        return routing["assignee"], routing
    spec = previous["spec"]
    routing = spec.get("routing")
    requested = routing["requested_assignee"] if routing is not None else spec["assignee"].strip().lower()
    if assignee != requested:
        raise MissionStoreError("this task request already has a different assignee instruction")
    return spec["assignee"], routing
