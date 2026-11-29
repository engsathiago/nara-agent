"""Bind an existing mission to the calling session through a plugin tool."""

from __future__ import annotations

from typing import Any

from nara_cli.goals import load_goal
from plugins.mission_control.contracts import MissionStatus, TERMINAL_MISSION_STATUSES
from plugins.mission_control.goal_bridge import bind_mission_goal
from plugins.mission_control.store import MissionStore, MissionStoreError


MISSION_RESUME_SCHEMA = {
    "name": "nara_mission_resume",
    "description": (
        "Resume an existing Nara mission in this conversation. Use its mission_id; "
        "the runtime supplies the current session identity."
    ),
    "parameters": {
        "type": "object",
        "properties": {"mission_id": {"type": "string"}},
        "required": ["mission_id"],
        "additionalProperties": False,
    },
}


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
