"""Bind an existing mission to the calling session through a plugin tool."""

from __future__ import annotations

import re
from typing import Any

from nara_cli.goals import load_goal
from plugins.mission_control.contracts import MissionStatus, TERMINAL_MISSION_STATUSES
from plugins.mission_control.goal_bridge import bind_mission_goal
from plugins.mission_control.store import MissionStore, MissionStoreError


MISSION_RESUME_SCHEMA = {
    "name": "nara_mission_resume",
    "description": (
        "Mission Control status and continuation: resume or continue an existing mission by "
        "mission_id. Retomar ou continuar missão existente pelo ID e consultar seu estado na "
        "sessão atual. The runtime supplies the session identity."
    ),
    "parameters": {
        "type": "object",
        "properties": {"mission_id": {"type": "string"}},
        "required": ["mission_id"],
        "additionalProperties": False,
    },
}


_CONTINUATION_INTENT = re.compile(
    r"\b(?:continue|continuar|continua|retome|retomar|retoma|prossiga|prosseguir|"
    r"resume|resuming)\b", re.IGNORECASE)
_MISSION_WORD = re.compile(r"\b(?:miss[aã]o|mission)\b", re.IGNORECASE)
_ID_TOKEN = re.compile(r"(?<![\w.-])[\w][\w.:-]{2,127}(?![\w.-])")


def pre_llm_mission_context(user_message: Any = "", session_id: str = "", **_: Any) -> dict[str, str] | None:
    """Point a continuation request to the durable mission store only for an exact known ID."""
    text = user_message if isinstance(user_message, str) else ""
    if not session_id or not _CONTINUATION_INTENT.search(text) or not _MISSION_WORD.search(text):
        return None
    store = MissionStore.open_default()
    for candidate in _ID_TOKEN.findall(text):
        mission = store.get(candidate)
        if mission is None or mission.status in TERMINAL_MISSION_STATUSES:
            continue
        bound = str(mission.goal_ref.get("session_id") or "")
        if bound and bound != session_id:
            continue
        return {"context": (
            f"[Nara Mission Control: existing mission_id={candidate}]\n"
            "This mission is stored in Mission Control, independently of the memory provider. "
            "To continue it in this session, call nara_mission_resume through tool_call "
            f"with mission_id={candidate}. Read the tool result before describing its status."
        )}
    return None


def resume_mission_tool(mission_id: str, *, session_id: str = "", **_: Any) -> dict[str, Any]:
    mission_id = str(mission_id or "").strip()
    session_id = str(session_id or "").strip()
    if not mission_id or not session_id:
        return {"status": "refused", "reason": "mission_id and runtime session_id are required"}
    store = MissionStore.open_default()
    mission = store.get(mission_id)
    if mission is None:
        return {"status": "refused", "reason": "mission not found", "mission_id": mission_id}
    bound_session = str(mission.goal_ref.get("session_id") or "")
    if bound_session and bound_session != session_id:
        return {"status": "refused", "reason": "mission belongs to another session",
                "mission_id": mission_id}
    if mission.status in TERMINAL_MISSION_STATUSES:
        return {"status": "refused", "reason": "mission is terminal", "mission_id": mission_id}
    if mission.status is MissionStatus.NEEDS_INPUT:
        return {"status": "needs_input", "reason": "mission requires explicit reconciliation",
                "mission_id": mission_id}

    try:
        bind_mission_goal(store, mission_id, session_id)
    except MissionStoreError as exc:
        return {"status": "refused", "reason": str(exc), "mission_id": mission_id}
    persisted_goal = load_goal(session_id)
    if persisted_goal is None or persisted_goal.goal != mission.objective:
        return {"status": "goal_unavailable", "reason": "session goal did not persist",
                "mission_id": mission_id, "session_id": session_id}
    if mission.status is MissionStatus.DRAFT:
        mission = store.transition(mission_id, MissionStatus.PLANNED, actor_id="mission-leader",
                                   idempotency_key=f"surface:{session_id}:planned")
    if mission.status in {MissionStatus.PLANNED, MissionStatus.WAITING}:
        mission = store.transition(mission_id, MissionStatus.RUNNING, actor_id="mission-leader",
                                   idempotency_key=f"surface:{session_id}:running")
    return {"status": mission.status.value, "mission_id": mission_id,
            "session_id": session_id, "version": mission.version,
            "event_count": len(store.events(mission_id))}
