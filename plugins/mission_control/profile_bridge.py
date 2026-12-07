"""Exact Kanban provenance for a mission task assigned to another local profile.

Only trusted Mission Control hooks use this bridge. The model receives neither
the mission owner's home path nor its credentials; a shared board key is not a
grant until the owning store independently confirms the linked request.
"""

from __future__ import annotations

import os
from pathlib import Path

from plugins.mission_control.store import MissionStore, MissionStoreError


_OWNER_PREFIX = "mission:owner:"


def mission_creation_key(mission_id: str, request_key: str, assignee: str) -> str:
    """Freeze the mission owner in new cross-profile task provenance."""
    from nara_cli.profiles import current_profile_name, resolve_profile_env

    owner = current_profile_name(default="default")
    if assignee == owner:
        return f"mission:{mission_id}:task:{request_key}"
    try:
        resolve_profile_env(owner)
    except ValueError as exc:
        raise MissionStoreError("mission owner is not a live local profile") from exc
    return f"{_OWNER_PREFIX}{owner}:{mission_id}:task:{request_key}"


def _owner_from_key(key: str) -> str | None:
    if not key.startswith(_OWNER_PREFIX):
        return None
    owner, separator, rest = key[len(_OWNER_PREFIX):].partition(":")
    if not separator or not owner or ":task:" not in rest:
        return None
    from nara_cli.profiles import normalize_profile_name

    try:
        return owner if normalize_profile_name(owner) == owner else None
    except ValueError:
        return None


def _linked(mission, task_id: str, board: str, key: str, assignee: str) -> bool:
    return any(
        request.get("task_id") == task_id
        and isinstance(request.get("spec"), dict)
        and request["spec"].get("board") == board
        and request["spec"].get("idempotency_key") == key
        and request["spec"].get("assignee") == assignee
        for request in mission.task_requests.values()
    )


def is_mission_task(task_id: str, board: str | None = None) -> bool:
    """Identify a canonical mission card so missing provenance fails closed."""
    from nara_cli.kanban_provenance import task_binding

    if (os.environ.get("NARA_KANBAN_TASK") == task_id
            and os.environ.get("NARA_KANBAN_MISSION_TASK") == "1"):  # health: allow HX002 -- frozen worker provenance, not config
        return True
    board = board or os.environ.get("NARA_KANBAN_BOARD")
    binding = task_binding(board, task_id) if board else None
    return bool(binding and isinstance(binding.get("creation_key"), str)
                and binding["creation_key"].startswith("mission:"))


def store_for_task(*, task_id: str, board: str | None = None,
                   creation_key: str | None = None, profile: str | None = None) -> MissionStore | None:
    """Return the one owning store only after exact shared-board and request checks.

    Legacy same-profile tasks retain their local resolution. A cross-profile
    task must carry the versioned owner key and be assigned to this served
    profile; an arbitrary task ID or forged owner key cannot select a store.
    """
    local = MissionStore.open_default()
    if local.path.is_file() and local.mission_for_task(task_id) is not None:
        return local
    board = board or os.environ.get("NARA_KANBAN_BOARD")
    if not board:
        return None
    from nara_cli.kanban_provenance import task_binding
    from nara_cli.profiles import current_profile_name, resolve_profile_env

    binding = task_binding(board, task_id)
    if binding is None:
        return None
    key, assignee = binding.get("creation_key"), binding.get("assignee")
    if (not isinstance(key, str) or not isinstance(assignee, str)
            or (creation_key is not None and key != creation_key)
            or (profile is not None and assignee != profile)
            or assignee != current_profile_name(default="default")):
        return None
    owner = _owner_from_key(key)
    if owner is None or owner == assignee:
        return None
    try:
        home = Path(resolve_profile_env(owner))
    except ValueError:
        return None
    path = home / "plugin-data" / "mission-control" / "missions.db"
    if not path.is_file():
        return None
    origin = MissionStore(path)
    mission = origin.mission_for_task(task_id)
    return origin if mission is not None and _linked(mission, task_id, board, key, assignee) else None
