"""Runtime hooks that bind real tool calls to mission effect receipts."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.competence import CompetenceRegistry
from plugins.mission_control.contracts import EffectStatus, Receipt, VerificationStatus
from plugins.mission_control.effect_observers import LOCAL_FILE_RECOVERY_METHOD
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.policy import PolicyEngine
from plugins.mission_control.profile_bridge import is_mission_task, store_for_task
from plugins.mission_control.privacy import redact_sensitive
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore, MissionStoreError


LARGE_RESULT_BYTES = 16 * 1024
_FILE_INTENT_BLOCK = "Mission file write deferred: "
_RUN_INTENT_BLOCK = "Mission run tool deferred: "


def _worker_run_identity(task_id: str) -> dict[str, Any] | None:
    """Read the dispatcher's exact run identity from the bound worker process."""
    if os.environ.get("NARA_KANBAN_TASK") != task_id:
        return None
    try:
        return {"board": os.environ["NARA_KANBAN_BOARD"],
                "profile": os.environ["NARA_PROFILE"],
                "run_id": int(os.environ["NARA_KANBAN_RUN_ID"]),
                "claim_lock": os.environ["NARA_KANBAN_CLAIM_LOCK"]}
    except (KeyError, ValueError):
        return None


def _expected_file_effect(tool_name: str, args: dict[str, Any], task_id: str) -> dict[str, str]:
    """Bind a host file overwrite to the receipt before dispatching the tool."""
    if tool_name != "write_file" or not isinstance(args.get("path"), str) or not isinstance(args.get("content"), str):
        return {}
    from tools.file_tools_paths import (
        _resolve_path_for_task, _terminal_env_type_for_task, _uses_container_paths,
    )

    if _terminal_env_type_for_task(task_id) != "local" or _uses_container_paths(task_id):
        return {}

    try:
        resolved = _resolve_path_for_task(args["path"], task_id)
    except (OSError, ValueError):
        return {}
    if not isinstance(resolved, Path):
        return {}  # Remote and container paths require their own destination observer.
    return {"kind": "local_file_sha256_v1", "path": str(resolved),
            "sha256": hashlib.sha256(args["content"].encode("utf-8")).hexdigest()}


def _receipt_id(mission_id: str, task_id: str, session_id: str, turn_id: str, tool_call_id: str) -> str:
    digest = hashlib.sha256(f"v2\0{mission_id}\0{task_id}\0{session_id}\0{turn_id}\0{tool_call_id}".encode()).hexdigest()
    return f"tool:{digest}"


def _legacy_receipt_id(mission_id: str, task_id: str, tool_call_id: str) -> str:
    digest = hashlib.sha256(f"{mission_id}\0{task_id}\0{tool_call_id}".encode()).hexdigest()
    return f"tool:{digest}"


def _target(args: dict[str, Any]) -> str:
    for key in ("path", "file_path", "url", "target", "command", "cmd", "query"):
        value = args.get(key)
        if isinstance(value, (str, int, float)) and str(value).strip():
            return str(redact_sensitive(value, key=key)).strip()[:1000]
    safe_args = redact_sensitive(args)
    return json.dumps(safe_args, sort_keys=True, ensure_ascii=False, default=str)[:1000] or "(no target)"


def _result_bytes(result: Any) -> bytes:
    if isinstance(result, bytes):
        return result
    if isinstance(result, str):
        return result.encode("utf-8", errors="replace")
    return json.dumps(result, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")


def _ledger_for_store(missions: MissionStore) -> ExperienceLedger:
    if missions.path == MissionStore.open_default().path:
        return ExperienceLedger.open_default()
    return ExperienceLedger(Path(missions.path).parent / "experience-ledger.db")


def _computer_effect(result: Any) -> str | None:
    """Read the driver's effect verdict separately from tool-call success."""
    try:
        payload = json.loads(result) if isinstance(result, str) else result
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    effect = payload.get("effect")
    if effect is None and isinstance(payload.get("meta"), dict):
        effect = payload["meta"].get("effect")
    if payload.get("ok") is False:
        if isinstance(effect, str) and effect.lower() in {"unverifiable", "unknown", "suspected_noop"}:
            return effect.lower()
        return "failed"
    if isinstance(effect, str):
        return effect.lower()
    return None


def pre_tool_call(
    tool_name: str = "",
    args: dict[str, Any] | None = None,
    task_id: str = "",
    session_id: str = "",
    tool_call_id: str = "",
    turn_id: str = "",
    **_: Any,
) -> dict[str, str] | None:
    """Persist intent before a real tool call belonging to a linked mission task."""
    if tool_name and isinstance(args, dict):
        policy_result = PolicyEngine.open_default().guard_tool(
            tool_name, args, surface="runtime", actor_id=session_id or "runtime-agent")
        if policy_result:
            return policy_result
    if not (tool_name and task_id and tool_call_id and isinstance(args, dict)):
        return
    missions = store_for_task(task_id=task_id)
    mission = missions.mission_for_task(task_id) if missions is not None else None
    if mission is None:
        if is_mission_task(task_id):
            return {"action": "error", "message": _RUN_INTENT_BLOCK + "mission task binding is unavailable"}
        return
    if tool_name == "kanban_complete":
        from plugins.mission_control.file_completion import file_completion_error

        error = file_completion_error(mission, task_id)
        if error:
            return {"action": "error", "message": error}
    receipt_id = _receipt_id(mission.mission_id, task_id, session_id, turn_id, tool_call_id)
    receipt = Receipt(
        receipt_id=receipt_id,
        mission_id=mission.mission_id,
        task_id=task_id,
        intention=f"execute tool {tool_name}",
        agent_id=session_id or "runtime-agent",
        tool=tool_name,
        target=_target(args),
        idempotency_key=f"tool-call:{receipt_id}",
        adapter_version="runtime-hook-v2",
        expected_effect=_expected_file_effect(tool_name, args, task_id),
    )
    kanban_task = any(request.get("task_id") == task_id
                      and request.get("spec", {}).get("board")
                      for request in mission.task_requests.values())
    if kanban_task:
        try:
            missions.prepare_receipt(receipt,
                fence_runtime_file=receipt.expected_effect.get("kind") == "local_file_sha256_v1",
                runtime_run_identity=_worker_run_identity(task_id), fence_runtime_run=True)
        except (MissionStoreError, OSError, sqlite3.Error) as exc:
            return {"action": "error", "message": f"{_RUN_INTENT_BLOCK}{exc}"}
    elif receipt.expected_effect.get("kind") == "local_file_sha256_v1":
        try:
            missions.prepare_receipt(receipt, fence_runtime_file=True)
        except (MissionStoreError, OSError, sqlite3.Error) as exc:
            return {"action": "error", "message": f"{_FILE_INTENT_BLOCK}{exc}"}
    else:
        ReceiptStore(missions).prepare(receipt)
    _ledger_for_store(missions).record(
        event_id=f"tool-start:{receipt_id}",
        kind="tool.started",
        mission_id=mission.mission_id,
        task_id=task_id,
        session_id=session_id or None,
        turn_id=turn_id or None,
        agent_id=session_id or "runtime-agent",
        status="pending",
        tool=tool_name,
        payload={"argument_keys": sorted(args), "target": _target(args)},
    )


def post_tool_call(
    tool_name: str = "",
    args: dict[str, Any] | None = None,
    result: Any = None,
    task_id: str = "",
    session_id: str = "",
    tool_call_id: str = "",
    turn_id: str = "",
    status: str = "",
    error_type: str | None = None,
    error_message: str | None = None,
    duration_ms: int = 0,
    **_: Any,
) -> None:
    """Settle a prepared runtime receipt and offload large results by hash."""
    if (status == "blocked" and error_type == "plugin_block"
            and any(prefix in (error_message or "") for prefix in
                    (_FILE_INTENT_BLOCK, _RUN_INTENT_BLOCK))):
        # A rejected replay did not acquire the existing intent and cannot settle it.
        return
    if not (task_id and tool_call_id):
        return
    missions = store_for_task(task_id=task_id)
    mission = missions.mission_for_task(task_id) if missions is not None else None
    if mission is None:
        return
    receipt_id = _receipt_id(mission.mission_id, task_id, session_id, turn_id, tool_call_id)
    receipts = ReceiptStore(missions)
    if receipts.get(mission.mission_id, receipt_id) is None:
        # An in-flight call prepared before v2 can still settle, but only for
        # its original agent. A different worker never adopts a legacy intent.
        legacy_id = _legacy_receipt_id(mission.mission_id, task_id, tool_call_id)
        legacy = receipts.get(mission.mission_id, legacy_id)
        if legacy is None or legacy.agent_id != (session_id or "runtime-agent"):
            return
        receipt_id = legacy_id
    content = _result_bytes(result)
    artifact_ids: list[str] = []
    captured = None
    if (status.lower() == "ok" and tool_name != "skill_view"
            and mission.constraints.get("native_skill_result_tool") == tool_name):
        from plugins.mission_control.native_skill_outcome import capture_runtime_output

        captured = capture_runtime_output(
            missions, mission, tool_name=tool_name, session_id=session_id,
            tool_call_id=tool_call_id, content=content)
        if captured is not None:
            artifact_ids.append(captured.artifact_id)
    observed_result: dict[str, Any] = {
        "status": status or "unknown",
        "duration_ms": duration_ms,
        "result_sha256": hashlib.sha256(content).hexdigest(),
        "result_size_bytes": len(content),
    }
    if len(content) >= LARGE_RESULT_BYTES and captured is None:
        artifact = ArtifactStore(
            missions, Path(missions.path).parent / "artifacts",
        ).put_bytes(
            mission.mission_id,
            content,
            producer_id=session_id or "runtime-agent",
            media_type="application/json" if not isinstance(result, (str, bytes)) else "text/plain",
            metadata={"tool": tool_name, "tool_call_id": tool_call_id, "kind": "tool-result"},
        )
        artifact_ids.append(artifact.artifact_id)
        observed_result["result_offloaded"] = True
    normalized = status.lower()
    reported_effect = _computer_effect(result) if tool_name == "computer_use" else None
    if reported_effect is not None:
        observed_result["tool_effect"] = reported_effect
    if (normalized == "cancelled" or "timeout" in (error_type or "").lower()
            or reported_effect in {"unverifiable", "unknown", "suspected_noop"}):
        effect_status = EffectStatus.UNKNOWN
    elif normalized == "ok" and reported_effect != "failed":
        effect_status = EffectStatus.CONFIRMED
    else:
        effect_status = EffectStatus.FAILED
    try:
        receipts.settle(
            mission.mission_id,
            receipt_id,
            effect_status,
            observed_result=observed_result,
            artifact_ids=artifact_ids,
            error=error_message or ("tool effect requires independent verification"
                                    if effect_status is EffectStatus.UNKNOWN and reported_effect else None),
            idempotency_key=f"tool-settle:{receipt_id}:{effect_status.value}",
        )
    except MissionStoreError:
        # Duplicate terminal observer delivery is harmless; incompatible state
        # remains visible in the durable receipt and must not be overwritten.
        current = receipts.get(mission.mission_id, receipt_id)
        if current is None or current.effect_status is not effect_status:
            raise
    _ledger_for_store(missions).record(
        event_id=(f"tool-end:{mission.mission_id}:{tool_call_id}"
                  if receipt_id == _legacy_receipt_id(mission.mission_id, task_id, tool_call_id)
                  else f"tool-end:{receipt_id}"),
        kind="tool.completed",
        mission_id=mission.mission_id,
        task_id=task_id,
        session_id=session_id or None,
        turn_id=turn_id or None,
        agent_id=session_id or "runtime-agent",
        status="ok" if effect_status is EffectStatus.CONFIRMED else effect_status.value,
        tool=tool_name,
        duration_ms=duration_ms,
        payload={
            "error_type": error_type,
            "result_sha256": observed_result["result_sha256"],
            "result_size_bytes": observed_result["result_size_bytes"],
            "artifact_ids": artifact_ids,
        },
    )
    if tool_name == "skill_view" and effect_status is EffectStatus.CONFIRMED and isinstance(args, dict):
        from plugins.mission_control.study_regression import record_skill_load

        record_skill_load(missions=missions, mission_id=mission.mission_id, task_id=task_id,
                          session_id=session_id, tool_call_id=tool_call_id, args=args,
                          result=result, status=normalized)
    if effect_status is not EffectStatus.CONFIRMED:
        CompetenceRegistry(Path(missions.path).parent / "competence.db").record_gap(
            f"tool.{tool_name or 'unknown'}",
            (f"Verify uncertain {tool_name or 'tool'} effect" if effect_status is EffectStatus.UNKNOWN
             else f"Recover failed {tool_name or 'tool'} execution"),
            (
                f"effect_status={effect_status.value}; error_type={error_type or 'unknown'}; "
                f"result_sha256={observed_result['result_sha256']}"
            ),
            impact=4 if effect_status is EffectStatus.UNKNOWN else 3,
            source_mission_id=mission.mission_id,
            source_task_id=task_id,
            evidence_artifact_ids=artifact_ids,
        )
    elif tool_name == "kanban_complete":
        from plugins.mission_control.file_completion import reconcile_completed_file

        reconcile_completed_file(missions, missions.get(mission.mission_id))


def pre_llm_recovered_effect_context(task_id: str = "", session_id: str = "", **_: Any) -> dict[str, str] | None:
    """Give a resumed worker independently observed effects of its predecessor."""
    from nara_cli.kanban_provenance import owned_task_id

    if not task_id or not session_id or task_id != owned_task_id():
        return None
    missions = store_for_task(task_id=task_id)
    mission = missions.mission_for_task(task_id) if missions is not None else None
    if mission is None:
        return None
    destinations = []
    browser_receipts = []
    for receipt in mission.receipts.values():
        expected = receipt.get("expected_effect") or {}
        if (receipt["task_id"] != task_id or receipt["agent_id"] == session_id
                or receipt["effect_status"] != EffectStatus.CONFIRMED
                or receipt.get("verification_status") != VerificationStatus.PASS):
            continue
        if (receipt["tool"] == "write_file"
                and receipt.get("verification_method") == LOCAL_FILE_RECOVERY_METHOD
                and expected.get("kind") == "local_file_sha256_v1"):
            destinations.append(f'Recovered write_file destination: {json.dumps(expected["path"])}\n'
                                f'Observed SHA-256: {expected["sha256"]}')
        elif (receipt["tool"] == "browser_exec" and receipt.get("verification_method")
              and receipt.get("destination_operation_id")):
            browser_receipts.append(json.dumps(receipt["receipt_id"]))
    if destinations or browser_receipts:
        parts = [
            "Mission Control recovered these write_file effects from a prior attempt. "
            "Read back the existing files and continue from the verified progress. "
            "If the bytes match the observed digest, preserve the files and skip rewriting them.",
            *destinations,
        ] if destinations else []
        if browser_receipts:
            parts.extend([
                "Mission Control independently verified a browser effect from a prior attempt. "
                "Read the destination state before continuing; do not submit it again. "
                "If the destination disagrees, stop and request reconciliation.",
                *(f"Recovered browser_exec receipt: {receipt_id}" for receipt_id in browser_receipts),
            ])
        return {"context": "\n".join(parts)}
