"""Authenticated dashboard projection of Mission Control's canonical stores."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import math
import re
from pathlib import Path
from sqlite3 import Error as SQLiteError
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from plugins.mission_control.competence import CompetenceRegistry
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.evolution import EvolutionLab
from plugins.mission_control.fleet import FleetCoordinator
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.policy import PolicyEngine
from plugins.mission_control.privacy import PrivacyControl
from plugins.mission_control.reverse_lab import ReverseEngineeringLab
from plugins.mission_control.contracts import EffectStatus, LeaseStatus, MissionStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import (
    IdempotencyConflictError, MissionNotFoundError, MissionStore, MissionStoreError,
    MissionVersionConflictError,
)
from plugins.mission_control.trading_lab import TradingLab
from plugins.mission_control.dashboard.request_cost_projection import request_cost_projection
from plugins.mission_control.worker_attribution import admitted_context_grant, admitted_session
from plugins.mission_control.workers import WorkerLeaseService
from nara_cli.kanban_operator import (
    available_profiles, post_worker_message, reassign_queued_task, stop_active_task,
    task_assignment, worker_messages,
)


router = APIRouter()
_LIVE_MISSIONS = frozenset({"running", "waiting", "needs_input", "verifying"})
_PRESENT_LEASES = frozenset({"claimed", "active"})
_SAFE_LABEL = re.compile(r"[A-Za-z0-9_.:/+-]{1,80}\Z")
_DETAIL_LIMIT = 20
_PREVIEW_MAX_BYTES = 65_536
_PREVIEW_MEDIA_TYPES = frozenset({"text/plain", "text/markdown", "application/json"})
_NONRESUMABLE_JOB_CONSTRAINTS = frozenset({"study_job", "model_benchmark", "source_research"})


def _supports_office_pause(mission) -> bool:
    return not any(mission.constraints.get(key) for key in _NONRESUMABLE_JOB_CONSTRAINTS)


def _worker_message_target(mission, lease: dict, session_id: str | None) -> tuple | None:
    task_id, lease_id, profile = lease.get("task_id"), lease.get("lease_id"), lease.get("worker_id")
    if not session_id or not isinstance(task_id, str) or task_id not in mission.task_states:
        return None
    prefix = f"kanban:{task_id}:"
    run_text = lease_id[len(prefix):] if isinstance(lease_id, str) and lease_id.startswith(prefix) else ""
    if not run_text.isdecimal() or len(run_text) > 18 or not isinstance(profile, str):
        return None
    boards = {spec.get("board") for request in mission.task_requests.values()
              if isinstance(request, dict) and request.get("status") == "linked"
              and request.get("task_id") == task_id
              and isinstance((spec := request.get("spec")), dict)
              and isinstance(spec.get("board"), str) and spec.get("board")}
    if len(boards) != 1:
        return None
    return boards.pop(), task_id, int(run_text), profile, session_id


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


def _mission_row(mission, observed_at: datetime, request_cost_ledger: dict | None = None) -> dict[str, Any]:
    declared_budget = mission.budget.get("budget_usd")
    worker_budget_usd = (declared_budget if type(declared_budget) in (int, float)
                         and math.isfinite(declared_budget) and declared_budget >= 0 else None)
    if worker_budget_usd is not None and request_cost_ledger is None:
        request_cost_ledger = request_cost_projection({mission.mission_id: worker_budget_usd})[mission.mission_id]
    leases = list(mission.leases.values())
    receipt_counts = _counts(item.get("effect_status") for item in mission.receipts.values())
    unresolved_effects = [{
        "receipt_id": item.get("receipt_id"), "task_id": item.get("task_id"),
        "effect_status": item.get("effect_status"), "tool": item.get("tool"),
        "target": item.get("target"), "intention": item.get("intention"),
        "attempted_at": item.get("attempted_at"),
    } for item in mission.receipts.values()
        if item.get("effect_status") in {EffectStatus.PENDING.value, EffectStatus.UNKNOWN.value}]
    task_specs: dict[str, dict[str, Any]] = {}
    for request in mission.task_requests.values():
        if not isinstance(request, dict) or request.get("status") != "linked":
            continue
        task_id, spec = request.get("task_id"), request.get("spec")
        if isinstance(task_id, str) and isinstance(spec, dict):
            task_specs.setdefault(task_id, spec)

    tasks = []
    for task_id, status in mission.task_states.items():
        spec = task_specs.get(task_id, {})
        title, parents = spec.get("title"), spec.get("parents")
        task: dict[str, Any] = {"task_id": task_id, "status": status}
        if isinstance(title, str) and title.strip():
            task["title"] = title
        if isinstance(parents, list) and (parent_ids := [item for item in parents if isinstance(item, str)]):
            task["parents"] = parent_ids
        board = spec.get("board")
        if isinstance(board, str) and board:
            assignment = task_assignment(board, task_id)
            if assignment is not None:
                task["assignment"] = assignment
        tasks.append(task)
    return {
        "mission_id": mission.mission_id, "objective": mission.objective,
        "status": mission.status.value, "version": mission.version,
        "pause_supported": _supports_office_pause(mission),
        "worker_budget_usd": worker_budget_usd,
        "request_cost_ledger": request_cost_ledger,
        "updated_at": mission.updated_at,
        "tasks": tasks,
        "workers": [{
            "lease_id": item.get("lease_id"), "worker_id": item.get("worker_id"),
            "task_id": item.get("task_id"), "status": item.get("status"),
            "presence": _lease_presence(item, observed_at),
            "claimed_at": item.get("claimed_at"),
            "model": item.get("model"), "provider": item.get("provider"),
        } for item in leases],
        "receipt_counts": receipt_counts,
        "unresolved_effect_count": receipt_counts.get("pending", 0) + receipt_counts.get("unknown", 0),
        "unresolved_effects": unresolved_effects,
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
    declared = {mission.mission_id: mission.budget["budget_usd"] for mission in mission_records
                if type(mission.budget.get("budget_usd")) in (int, float)
                and math.isfinite(mission.budget["budget_usd"]) and mission.budget["budget_usd"] >= 0}
    request_costs = request_cost_projection(declared)
    rows = [_mission_row(mission, observed_at, request_costs.get(mission.mission_id))
            for mission in mission_records]
    present_workers = {
        worker["worker_id"]
        for row in rows if row["status"] in _LIVE_MISSIONS
        for worker in row["workers"]
        if worker["presence"] in _PRESENT_LEASES and worker["worker_id"]
    }
    worker_by_session: dict[tuple[str, str, str], set[str]] = {}
    for mission in mission_records:
        for lease in mission.leases.values():
            session_id = admitted_session(mission, lease)
            task_id, worker_id = lease.get("task_id"), lease.get("worker_id")
            if session_id and isinstance(task_id, str) and isinstance(worker_id, str) and worker_id:
                worker_by_session.setdefault((mission.mission_id, task_id, session_id), set()).add(worker_id)
    try:
        ledger = ExperienceLedger.open_default()
        mission_ids = [mission.mission_id for mission in mission_records]
        activity = ledger.recent_tool_activity(mission_ids, include_session=True)
        tool_failures = ledger.office_tool_failures(mission_ids)
        activity_available = True
    except (OSError, RuntimeError, SQLiteError):
        activity = []
        tool_failures = {"count": 0, "recent": []}
        activity_available = False
    for event in activity:
        workers = worker_by_session.get((event["mission_id"], event["task_id"], event.pop("session_id")), set())
        event["worker_id"] = next(iter(workers)) if len(workers) == 1 else None
    return {
        "schema_version": 1, "authority": "mission_control",
        "missions": rows,
        "activity": activity,
        "activity_available": activity_available,
        "tool_failures": tool_failures,
        "tool_failures_available": activity_available,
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
        "operator_profiles": available_profiles(),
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


def _evidence_id(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:16]


def _safe_label(value: Any, fallback: str) -> str:
    return value if isinstance(value, str) and _SAFE_LABEL.fullmatch(value) else fallback


def _previewable_artifact(item: dict[str, Any], root: Path) -> bool:
    digest = item.get("sha256")
    return (isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest) is not None
            and item.get("artifact_id") == f"sha256:{digest}"
            and item.get("media_type") in _PREVIEW_MEDIA_TYPES
            and isinstance(item.get("size_bytes"), int)
            and 0 <= item["size_bytes"] <= _PREVIEW_MAX_BYTES
            and item.get("location") == str(root / digest[:2] / digest))


@router.get("/missions/{mission_id}/workers/{lease_id}")
def get_worker_detail(mission_id: str, lease_id: str) -> dict[str, Any]:
    """Whitelist persisted lease and task evidence; raw mission payloads stay private."""
    store = MissionStore.open_default()
    mission = store.get(mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    lease = mission.leases.get(lease_id)
    if not isinstance(lease, dict) or lease.get("lease_id") != lease_id:
        raise HTTPException(status_code=404, detail="worker lease not found")
    task_id = lease.get("task_id")
    if not isinstance(task_id, str) or task_id not in mission.task_states:
        raise HTTPException(status_code=404, detail="task not found")
    receipts = [item for item in mission.receipts.values()
                if isinstance(item, dict) and item.get("task_id") == task_id]
    receipts.sort(key=lambda item: (str(item.get("attempted_at") or ""), str(item.get("receipt_id") or "")), reverse=True)
    artifact_ids = {artifact_id for receipt in receipts for artifact_id in receipt.get("artifact_ids", [])
                    if isinstance(artifact_id, str)}
    artifacts = [mission.artifacts[artifact_id] for artifact_id in artifact_ids
                 if isinstance(mission.artifacts.get(artifact_id), dict)]
    artifacts.sort(key=lambda item: str(item.get("artifact_id") or ""))
    artifact_root = ArtifactStore.open_default().root
    session_id = admitted_session(mission, lease)
    message_target = _worker_message_target(mission, lease, session_id)
    conversation = (worker_messages(message_target[0], task_id, run_id=message_target[2],
                                    profile=message_target[3]) if message_target else None)
    try:
        ledger = ExperienceLedger.open_default()
        task_evidence = ledger.office_task_evidence(mission_id, task_id)
        worker_evidence = ledger.office_task_evidence(mission_id, task_id, session_id=session_id) if session_id else None
        ledger_available = True
    except (OSError, RuntimeError, SQLiteError):
        task_evidence = {"activity": [], "usage": None, "api_retry_attempts": None,
                         "api_failed_attempts": None}
        worker_evidence = None
        ledger_available = False
    linked_artifact_ids = {_evidence_id(artifact_id) for artifact_id in artifact_ids}
    for event in task_evidence["activity"]:
        event["artifact_ids"] = [identity for identity in event["artifact_ids"]
                                 if identity in linked_artifact_ids]
    worker_linked_ids = {_evidence_id(str(item.get("artifact_id") or "")) for item in artifacts
                         if item.get("producer_id") == session_id}
    if worker_evidence is not None:
        for event in worker_evidence["activity"]:
            event["artifact_ids"] = [identity for identity in event["artifact_ids"]
                                     if identity in worker_linked_ids]
    worker_artifact_ids = {identity for event in (worker_evidence or {}).get("activity", [])
                           for identity in event["artifact_ids"]}
    worker_artifacts = [item for item in artifacts
                        if _evidence_id(str(item.get("artifact_id") or "")) in worker_artifact_ids]
    observed_at = datetime.now(UTC)
    office_action_count = store.count_events(
        mission_id, event_type="mission.status_changed", actor_id="nara-office-user",
    )
    return {
        "authority": "mission_control", "evidence_scope": "task",
        "mission": {"mission_id": mission_id, "status": mission.status.value,
                    "version": mission.version, "unresolved_effect_count":
                    _counts(item.get("effect_status") for item in mission.receipts.values()).get("pending", 0)
                    + _counts(item.get("effect_status") for item in mission.receipts.values()).get("unknown", 0),
                    "office_action_count": office_action_count},
        "task": {"task_id": task_id, "status": mission.task_states[task_id],
                 "context_grant": admitted_context_grant(mission, lease, session_id)},
        "conversation_available": conversation is not None,
        "conversation": conversation or [],
        "lease": {"lease_id": lease_id, "worker_id": lease.get("worker_id"),
                  "status": lease.get("status"), "presence": _lease_presence(lease, observed_at),
                  "claimed_at": lease.get("claimed_at"), "heartbeat_at": lease.get("heartbeat_at"),
                  "expires_at": lease.get("expires_at"), "model": lease.get("model"),
                  "provider": lease.get("provider")},
        "activity": task_evidence["activity"], "ledger_available": ledger_available,
        "usage": task_evidence["usage"], "api_retry_attempts": task_evidence["api_retry_attempts"],
        "api_failed_attempts": task_evidence["api_failed_attempts"],
        "worker_evidence": None if worker_evidence is None else {
            "activity": worker_evidence["activity"], "usage": worker_evidence["usage"],
            "api_retry_attempts": worker_evidence["api_retry_attempts"],
            "api_failed_attempts": worker_evidence["api_failed_attempts"],
            "artifact_count": len(worker_artifacts),
            "artifacts": [{"id": _evidence_id(str(item.get("artifact_id") or "")),
                           "preview_id": item["artifact_id"] if _previewable_artifact(item, artifact_root) else None,
                           "media_type": _safe_label(item.get("media_type"), "artifact"),
                           "size_bytes": item.get("size_bytes") if isinstance(item.get("size_bytes"), int) else None}
                          for item in worker_artifacts[:_DETAIL_LIMIT]],
        },
        "receipt_count": len(receipts),
        "receipts": [{"id": _evidence_id(str(item.get("receipt_id") or "")),
                      "tool": _safe_label(item.get("tool"), "tool"),
                      "effect_status": item.get("effect_status") if item.get("effect_status") in
                      {"pending", "confirmed", "failed", "unknown", "cancelled"} else "unknown",
                      "attempted_at": item.get("attempted_at"),
                      "artifact_count": len(item.get("artifact_ids") or [])}
                     for item in receipts[:_DETAIL_LIMIT]],
        "artifact_count": len(artifacts),
        "artifacts": [{"id": _evidence_id(str(item.get("artifact_id") or "")),
                       "preview_id": item["artifact_id"] if _previewable_artifact(item, artifact_root) else None,
                       "media_type": _safe_label(item.get("media_type"), "artifact"),
                       "size_bytes": item.get("size_bytes") if isinstance(item.get("size_bytes"), int) else None}
                      for item in artifacts[:_DETAIL_LIMIT]],
    }


@router.get("/missions/{mission_id}/workers/{lease_id}/artifacts/{artifact_id}")
def preview_worker_artifact(mission_id: str, lease_id: str, artifact_id: str) -> JSONResponse:
    """Preview only verified, task-linked text in the canonical content store."""
    mission = MissionStore.open_default().get(mission_id)
    lease = mission.leases.get(lease_id) if mission else None
    if not isinstance(lease, dict) or lease.get("lease_id") != lease_id:
        raise HTTPException(status_code=404, detail="worker lease not found")
    task_id = lease.get("task_id")
    linked = any(isinstance(receipt, dict) and receipt.get("task_id") == task_id
                 and artifact_id in receipt.get("artifact_ids", []) for receipt in mission.receipts.values())
    store = ArtifactStore.open_default()
    item = mission.artifacts.get(artifact_id)
    if not linked or not isinstance(item, dict) or not _previewable_artifact(item, store.root):
        raise HTTPException(status_code=404, detail="artifact preview not available")
    try:
        content = store.read_bytes_bounded(mission_id, artifact_id, max_bytes=_PREVIEW_MAX_BYTES).decode("utf-8")
    except (OSError, UnicodeError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=409, detail="artifact verification failed") from exc
    return JSONResponse({"content": content, "media_type": item["media_type"]},
                        headers={"Cache-Control": "no-store"})


class MissionAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["resume", "pause", "cancel"]
    expected_version: int = Field(ge=1)
    request_id: str = Field(min_length=8, max_length=128)


class TaskReassignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: str = Field(min_length=1, max_length=80)
    expected_assignee: str | None = None


class WorkerStop(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_run_id: int = Field(gt=0)


class WorkerMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_run_id: int = Field(gt=0)
    request_id: str = Field(min_length=8, max_length=128)
    body: str = Field(min_length=1, max_length=2000)


class ReceiptReconciliation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["confirmed", "failed"]
    expected_version: int = Field(ge=1)
    request_id: str = Field(min_length=8, max_length=128)
    observation_method: str = Field(min_length=1, max_length=200)
    evidence_reference: str = Field(min_length=1, max_length=500)
    observation: str = Field(min_length=1, max_length=2000)


@router.post("/missions/{mission_id}/receipts/{receipt_id}/reconcile")
def reconcile_receipt(mission_id: str, receipt_id: str,
                      body: ReceiptReconciliation) -> dict[str, Any]:
    """Record a user's destination observation; never repeat the external effect."""
    store = MissionStore.open_default()
    mission = store.get(mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    if mission.status is not MissionStatus.NEEDS_INPUT:
        raise HTTPException(status_code=409, detail="mission is not awaiting reconciliation")
    if any(not value.strip() for value in (
            body.observation_method, body.evidence_reference, body.observation)):
        raise HTTPException(status_code=422, detail="destination observation and evidence are required")
    try:
        receipt = ReceiptStore(store).settle(
            mission_id, receipt_id, body.status,
            observed_result={"observation": body.observation.strip(),
                             "evidence_reference": body.evidence_reference.strip()},
            verification_method=f"office manual: {body.observation_method.strip()}",
            idempotency_key=f"office:receipt:{body.request_id}",
            expected_version=body.expected_version,
            actor_id="nara-office-user",
        )
    except (MissionNotFoundError, MissionVersionConflictError, IdempotencyConflictError,
            MissionStoreError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    changed = store.get(mission_id)
    return {"receipt": {"receipt_id": receipt.receipt_id,
                        "effect_status": receipt.effect_status.value,
                        "observed_result": receipt.observed_result,
                        "verification_method": receipt.verification_method},
            "mission": _mission_row(changed, datetime.now(UTC)),
            "event_count": len(store.events(mission_id))}


def _recovery_receipt_ids(store: MissionStore, mission_id: str) -> set[str] | None:
    """Find effects unresolved when the latest supervisor stop was recorded."""
    receipts: dict[str, str] = {}
    recovery: set[str] | None = None
    for event in store.events(mission_id):
        if event.event_type in {"mission.receipt_prepared", "mission.receipt_settled"}:
            item = event.payload["receipt"]
            receipts[item["receipt_id"]] = item["effect_status"]
        elif event.event_type == "mission.status_changed" and event.payload["status"] == "needs_input":
            recovery = ({receipt_id for receipt_id, status in receipts.items()
                         if status in {"pending", "unknown"}}
                        if event.actor_id == "mission-supervisor" else None)
    return recovery


@router.post("/missions/{mission_id}/actions")
def act_on_mission(mission_id: str, body: MissionAction) -> dict[str, Any]:
    """Apply an explicit Office action to the canonical mission, fenced by version."""
    store = MissionStore.open_default()
    mission = store.get(mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    if body.action == "pause" and not _supports_office_pause(mission):
        raise HTTPException(status_code=409, detail="this job has no resumable pause checkpoint")
    if body.action == "resume":
        unresolved = [item for item in mission.receipts.values()
                      if item.get("effect_status") in {"pending", "unknown"}]
        if unresolved:
            raise HTTPException(status_code=409, detail="external effects need destination reconciliation before resume")
        if mission.status is MissionStatus.NEEDS_INPUT:
            recovery = _recovery_receipt_ids(store, mission_id)
            if not recovery or any(
                not (item := mission.receipts.get(receipt_id))
                or item.get("effect_status") not in {"confirmed", "failed"}
                or not item.get("verification_method")
                or not item.get("observed_result", {}).get("observation")
                or not item.get("observed_result", {}).get("evidence_reference")
                for receipt_id in recovery
            ):
                raise HTTPException(status_code=409, detail="mission needs documented reconciliation before resume")
    target = {"resume": MissionStatus.RUNNING, "pause": MissionStatus.PAUSED,
              "cancel": MissionStatus.CANCELLED}[body.action]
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


@router.post("/missions/{mission_id}/tasks/{task_id}/reassign")
def reassign_mission_task(mission_id: str, task_id: str, body: TaskReassignment) -> dict[str, Any]:
    """Reassign a linked, queued Kanban task on its frozen mission board."""
    mission = MissionStore.open_default().get(mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    if mission.status not in {MissionStatus.PLANNED, MissionStatus.RUNNING,
                              MissionStatus.WAITING, MissionStatus.PAUSED, MissionStatus.NEEDS_INPUT}:
        raise HTTPException(status_code=409, detail="mission is not active")
    boards = {
        spec.get("board") for request in mission.task_requests.values()
        if isinstance(request, dict) and request.get("status") == "linked"
        and request.get("task_id") == task_id
        and isinstance((spec := request.get("spec")), dict)
        and isinstance(spec.get("board"), str) and spec.get("board")
    }
    if len(boards) != 1:
        raise HTTPException(status_code=404, detail="linked task with frozen board not found")
    board = boards.pop()
    try:
        applied = reassign_queued_task(board, task_id, body.profile,
                                       expected_assignee=body.expected_assignee)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not applied:
        raise HTTPException(status_code=409, detail="task is missing, claimed, terminal, or assignment changed")
    return {"task_id": task_id, "assignment": task_assignment(board, task_id)}


@router.post("/missions/{mission_id}/workers/{lease_id}/messages")
def message_mission_worker(mission_id: str, lease_id: str, body: WorkerMessage) -> dict[str, Any]:
    """Queue one durable note for the exact Kanban run; delivery is not inferred."""
    mission = MissionStore.open_default().get(mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    lease = mission.leases.get(lease_id)
    if not isinstance(lease, dict):
        raise HTTPException(status_code=404, detail="worker lease not found")
    target = _worker_message_target(mission, lease, admitted_session(mission, lease))
    if target is None:
        raise HTTPException(status_code=404, detail="admitted Kanban worker not found")
    board, task_id, run_id, profile, session_id = target
    if run_id != body.expected_run_id:
        raise HTTPException(status_code=409, detail="worker run changed")
    allow_new = (mission.status in {MissionStatus.RUNNING, MissionStatus.WAITING}
                 and _lease_presence(lease, datetime.now(UTC)) in _PRESENT_LEASES)
    try:
        result = post_worker_message(board, task_id, run_id=run_id, profile=profile,
                                     session_id=session_id, request_id=body.request_id,
                                     body=body.body, allow_new=allow_new)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=409, detail="worker run is no longer accepting messages")
    return {"task_id": task_id, **result}


@router.post("/missions/{mission_id}/workers/{lease_id}/stop")
def stop_mission_worker(mission_id: str, lease_id: str, body: WorkerStop) -> dict[str, Any]:
    """Stop only the Kanban run bound to this mission's current worker lease."""
    store = MissionStore.open_default()
    mission = store.get(mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    if mission.status not in {MissionStatus.RUNNING, MissionStatus.WAITING,
                              MissionStatus.PAUSED, MissionStatus.NEEDS_INPUT}:
        raise HTTPException(status_code=409, detail="mission is not active")
    lease = mission.leases.get(lease_id)
    task_id = lease.get("task_id") if isinstance(lease, dict) else None
    if (not isinstance(task_id, str) or task_id not in mission.task_states
            or lease_id != f"kanban:{task_id}:{body.expected_run_id}"
            or _lease_presence(lease, datetime.now(UTC)) not in _PRESENT_LEASES):
        raise HTTPException(status_code=404, detail="active Kanban worker lease not found")
    boards = {
        spec.get("board") for request in mission.task_requests.values()
        if isinstance(request, dict) and request.get("status") == "linked"
        and request.get("task_id") == task_id
        and isinstance((spec := request.get("spec")), dict)
        and isinstance(spec.get("board"), str) and spec.get("board")
    }
    if len(boards) != 1:
        raise HTTPException(status_code=404, detail="linked task with frozen board not found")
    result = stop_active_task(boards.pop(), task_id, expected_run_id=body.expected_run_id)
    if result is None:
        raise HTTPException(status_code=409, detail="run changed or worker identity cannot be verified")
    store.record_task_status(task_id, "blocked", idempotency_key=f"office:stop:{task_id}:{body.expected_run_id}",
                             actor_id="nara-office-user")
    if result["terminated"]:
        WorkerLeaseService(store).release(mission_id, lease_id, status=LeaseStatus.CANCELLED)
    return {"task_id": task_id, **result}
