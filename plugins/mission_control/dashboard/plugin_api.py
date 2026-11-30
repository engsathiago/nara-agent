"""Authenticated dashboard projection of Mission Control's canonical stores."""

from __future__ import annotations

from datetime import UTC, datetime
from sqlite3 import Error as SQLiteError
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from plugins.mission_control.competence import CompetenceRegistry
from plugins.mission_control.evolution import EvolutionLab
from plugins.mission_control.fleet import FleetCoordinator
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.policy import PolicyEngine
from plugins.mission_control.privacy import PrivacyControl
from plugins.mission_control.reverse_lab import ReverseEngineeringLab
from plugins.mission_control.contracts import MissionStatus
from plugins.mission_control.store import (
    IdempotencyConflictError, MissionNotFoundError, MissionStore, MissionStoreError,
    MissionVersionConflictError,
)
from plugins.mission_control.trading_lab import TradingLab


router = APIRouter()
_LIVE_MISSIONS = frozenset({"running", "waiting", "needs_input", "verifying"})
_PRESENT_LEASES = frozenset({"claimed", "active"})


def _lease_presence(lease: dict[str, Any], observed_at: datetime) -> str:
    """Derive current presence from the persisted lease deadline without changing a GET."""
    status = str(lease.get("status") or "unknown")
    if status == "expired":
        return "offline"
    if status not in _PRESENT_LEASES:
        return status
    try:
        deadline = datetime.fromisoformat(str(lease["expires_at"]))
        if deadline.tzinfo is None or deadline.astimezone(UTC) <= observed_at:
            return "offline"
    except (KeyError, TypeError, ValueError):
        return "offline"
    return status


def _mission_row(mission, observed_at: datetime) -> dict[str, Any]:
    leases = list(mission.leases.values())
    receipt_counts = _counts(item.get("effect_status") for item in mission.receipts.values())
    return {
        "mission_id": mission.mission_id, "objective": mission.objective,
        "status": mission.status.value, "version": mission.version,
        "updated_at": mission.updated_at,
        "tasks": [{"task_id": task_id, "status": status} for task_id, status in mission.task_states.items()],
        "workers": [{
            "lease_id": item.get("lease_id"), "worker_id": item.get("worker_id"),
            "task_id": item.get("task_id"), "status": item.get("status"),
            "presence": _lease_presence(item, observed_at),
            "claimed_at": item.get("claimed_at"),
            "model": item.get("model"), "provider": item.get("provider"),
        } for item in leases],
        "receipt_counts": receipt_counts,
        "unresolved_effect_count": receipt_counts.get("pending", 0) + receipt_counts.get("unknown", 0),
        "artifact_count": len(mission.artifacts),
        "verification_counts": _counts(item.get("status") for item in mission.verifications.values()),
        "diagnostics": list(mission.diagnostics.values()),
    }


def _counts(values) -> dict[str, int]:
    result: dict[str, int] = {}
    for value in values:
        key = str(value or "unknown")
        result[key] = result.get(key, 0) + 1
    return result


def office_state(*, observed_at: datetime | None = None) -> dict[str, Any]:
    observed_at = (observed_at or datetime.now(UTC)).astimezone(UTC)
    missions = MissionStore.open_default()
    competence = CompetenceRegistry.open_default()
    try:
        fleet = FleetCoordinator.open_default().status()
    except Exception as exc:
        fleet = {"hosts": [], "assignments": [], "degraded": str(exc)}
    try:
        evolution = EvolutionLab.open_default().status()
    except Exception as exc:
        evolution = {"experiments": [], "deployments": [], "degraded": str(exc)}
    try:
        trading = TradingLab.open_default().status()
    except Exception as exc:
        trading = {"labs": [], "degraded": str(exc), "live_available": False}
    try:
        reverse_lab = ReverseEngineeringLab.open_default().status()
    except Exception as exc:
        reverse_lab = {"investigations": [], "degraded": str(exc)}
    try:
        policy = PolicyEngine.open_default().status()
    except Exception as exc:
        policy = {"active": None, "degraded": str(exc)}
    try:
        privacy = PrivacyControl.open_default().status()
    except Exception as exc:
        privacy = {"degraded": str(exc)}
    mission_records = missions.list()
    rows = [_mission_row(mission, observed_at) for mission in mission_records]
    present_workers = {
        worker["worker_id"]
        for row in rows if row["status"] in _LIVE_MISSIONS
        for worker in row["workers"]
        if worker["presence"] in _PRESENT_LEASES and worker["worker_id"]
    }
    worker_by_task: dict[tuple[str, str], set[str]] = {}
    for mission in mission_records:
        for lease in mission.leases.values():
            task_id, worker_id = lease.get("task_id"), lease.get("worker_id")
            if isinstance(task_id, str) and isinstance(worker_id, str) and worker_id:
                worker_by_task.setdefault((mission.mission_id, task_id), set()).add(worker_id)
    try:
        activity = ExperienceLedger.open_default().recent_tool_activity(
            [mission.mission_id for mission in mission_records])
        activity_available = True
    except (OSError, RuntimeError, SQLiteError):
        activity = []
        activity_available = False
    for event in activity:
        workers = worker_by_task.get((event["mission_id"], event["task_id"]), set())
        event["worker_id"] = next(iter(workers)) if len(workers) == 1 else None
    return {
        "schema_version": 1, "authority": "mission_control",
        "missions": rows,
        "activity": activity,
        "activity_available": activity_available,
        "summary": {
            "missions": len(rows),
            "active": sum(row["status"] in {"planned", "running", "verifying"} for row in rows),
            "workers": len(present_workers),
            "artifacts": sum(row["artifact_count"] for row in rows),
        },
        "competencies": competence.current(), "gaps": competence.gaps(),
        "fleet": fleet, "evolution": evolution,
        "trading_lab": trading, "reverse_engineering_lab": reverse_lab,
        "policy": policy,
        "privacy": privacy,
    }


@router.get("/state")
def get_state() -> dict[str, Any]:
    return office_state()


@router.get("/missions/{mission_id}")
def get_mission(mission_id: str) -> dict[str, Any]:
    store = MissionStore.open_default()
    mission = store.get(mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    return {
        "mission": mission.to_dict(),
        "events": [event.to_dict() for event in store.events(mission_id)],
    }


class MissionAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["resume", "cancel"]
    expected_version: int = Field(ge=1)
    request_id: str = Field(min_length=8, max_length=128)


@router.post("/missions/{mission_id}/actions")
def act_on_mission(mission_id: str, body: MissionAction) -> dict[str, Any]:
    """Apply an explicit Office action to the canonical mission, fenced by version."""
    store = MissionStore.open_default()
    mission = store.get(mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    if body.action == "resume" and mission.status is MissionStatus.NEEDS_INPUT:
        raise HTTPException(status_code=409, detail="mission needs reconciliation before resume")
    target = MissionStatus.RUNNING if body.action == "resume" else MissionStatus.CANCELLED
    try:
        changed = store.transition(
            mission_id, target, actor_id="nara-office-user",
            reason=f"nara-office:{body.action}",
            idempotency_key=f"office:{body.request_id}",
            expected_version=body.expected_version,
        )
    except MissionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="mission not found") from exc
    except (MissionVersionConflictError, IdempotencyConflictError, MissionStoreError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    row = _mission_row(changed, datetime.now(UTC))
    return {"mission": row, "event_count": len(store.events(mission_id)),
            "effect_warning": ("Pending or unknown external effects still require reconciliation"
                               if row["unresolved_effect_count"] else None)}
