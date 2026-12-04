"""Admission snapshot for Kanban tasks with a durable Mission Control request."""

from plugins.mission_control.contracts import EffectStatus, MissionStatus, load_contract
from plugins.mission_control.store import MissionStore


def admit_kanban_dispatch(*, board: str, task_id: str, creation_key: str) -> bool:
    mission = MissionStore.open_default().mission_for_task(task_id)
    if mission is None or mission.status not in {MissionStatus.PLANNED, MissionStatus.RUNNING, MissionStatus.WAITING}:
        return False
    linked = any(
        request.get("task_id") == task_id
        and request["spec"].get("board") == board
        and request["spec"].get("idempotency_key") == creation_key
        for request in mission.task_requests.values()
    )
    return linked and all(
        load_contract(payload).effect_status not in {EffectStatus.PENDING, EffectStatus.UNKNOWN}
        for payload in mission.receipts.values()
    )
