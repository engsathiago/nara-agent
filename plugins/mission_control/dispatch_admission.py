"""Admission snapshot for Kanban tasks with a durable Mission Control request."""

import hashlib

from plugins.mission_control.contracts import EffectStatus, Mission, MissionStatus, load_contract
from plugins.mission_control.profile_bridge import store_for_task
from plugins.mission_control.store import validate_run_admission_snapshot


def admit_kanban_dispatch(*, board: str, task_id: str, creation_key: str) -> bool | str:
    store = store_for_task(task_id=task_id, board=board, creation_key=creation_key)
    mission = store.mission_for_task(task_id) if store is not None else None
    if mission is None or mission.status not in {MissionStatus.PLANNED, MissionStatus.RUNNING, MissionStatus.WAITING}:
        return False
    linked = any(
        request.get("task_id") == task_id
        and request["spec"].get("board") == board
        and request["spec"].get("idempotency_key") == creation_key
        for request in mission.task_requests.values()
    )
    if not linked or any(
        load_contract(payload).effect_status in {EffectStatus.PENDING, EffectStatus.UNKNOWN}
        for payload in mission.receipts.values()
    ):
        return False
    if mission.budget.get("budget_usd") is not None:
        from plugins.mission_control.request_budget import configured_contract

        if not configured_contract(board=board, task_id=task_id,
                                   mission_budget={"mission_id": mission.mission_id,
                                                   "limit_usd": mission.budget["budget_usd"]}):
            return "budget_unavailable"
    return True


def admit_kanban_run(*, board: str, task_id: str, profile: str, run_id: int,
                     claim_lock: str, creation_key: str, context_grant: dict | None = None) -> dict:
    store = store_for_task(task_id=task_id, board=board, creation_key=creation_key, profile=profile)
    if store is None:
        raise ValueError("mission task binding is missing")
    mission = store.mission_for_task(task_id)
    if mission is None:
        raise ValueError("mission task binding is missing")
    ready = True
    if mission.budget.get("budget_usd") is not None:
        from plugins.mission_control.request_budget import configured_contract

        ready = configured_contract(board=board, task_id=task_id,
                                    mission_budget={"mission_id": mission.mission_id,
                                                    "limit_usd": mission.budget["budget_usd"]})
    return store.admit_kanban_run(board=board, task_id=task_id, profile=profile,
                                  run_id=run_id, claim_lock=claim_lock,
                                  creation_key=creation_key, budget_contract_ready=ready,
                                  context_grant=context_grant)


def validate_kanban_run(*, admission: dict, board: str, task_id: str, profile: str,
                        run_id: int, claim_lock: str, creation_key: str) -> bool:
    expected = {"board": board, "task_id": task_id, "profile": profile,
                "run_id": run_id, "claim_lock_sha256": hashlib.sha256(claim_lock.encode()).hexdigest(),
                "creation_key": creation_key}
    return (isinstance(admission, dict)
            and all(admission.get(key) == value for key, value in expected.items())
            and (store := store_for_task(task_id=task_id, board=board,
                                         creation_key=creation_key, profile=profile)) is not None
            and store.validate_kanban_run(admission))


def validate_current_kanban_run(*, mission_snapshot: dict, mission_id: str,
                                board: str, task_id: str, profile: str,
                                run_id: int, claim_lock: str) -> bool:
    """Check a frozen worker policy against the current durable run grant."""
    mission = load_contract(mission_snapshot)
    if not isinstance(mission, Mission) or mission.mission_id != mission_id:
        return False
    expected = {"board": board, "task_id": task_id, "profile": profile, "run_id": run_id,
                "claim_lock_sha256": hashlib.sha256(claim_lock.encode()).hexdigest()}
    matches = [row for row in mission.run_admissions.values()
               if all(row.get(key) == value for key, value in expected.items())]
    return len(matches) == 1 and validate_run_admission_snapshot(mission, matches[0])
