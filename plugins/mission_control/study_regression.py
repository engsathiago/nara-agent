"""Attribute native-skill use and bound post-publication regression evidence."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.evolution import EvolutionLab
from plugins.mission_control.store import MissionStore, MissionStoreError


def record_skill_load(*, missions: MissionStore, mission_id: str, task_id: str,
                      session_id: str, tool_call_id: str, args: dict[str, Any],
                      result: Any, status: str) -> None:
    """Bind a successful main skill_view to the exact active admission."""
    if status != "ok" or args.get("file_path") or not isinstance(result, str):
        return
    try:
        viewed = json.loads(result)
    except (ValueError, TypeError):
        return
    if not isinstance(viewed, dict) or viewed.get("success") is not True:
        return
    name = args.get("name")
    if not isinstance(name, str) or viewed.get("name") != name:
        return
    active = []
    for job in missions.list(status="completed"):
        admission = job.diagnostics.get("skill_admission") or {}
        if (job.constraints.get("study_job") and admission.get("status") == "active"
                and admission.get("skill_name") == name):
            active.append((job, admission))
    if len(active) != 1:
        return
    job, admission = active[0]
    variant_id, experiment_id = admission.get("variant_id"), admission.get("experiment_id")
    if not variant_id or not experiment_id or EvolutionLab.open_default().active_variant(experiment_id) != variant_id:
        return
    skill_dir = Path(viewed.get("skill_dir") or "")
    expected = Path(admission.get("skill_name") or "")
    if skill_dir.name != expected.name or not skill_dir.is_dir():
        return
    installed = skill_dir / "SKILL.md"
    if not installed.is_file() or hashlib.sha256(installed.read_bytes()).hexdigest() != admission.get("skill_sha256"):
        return
    diagnostic_id = "skill-use:" + hashlib.sha256(f"{job.mission_id}\0{variant_id}".encode()).hexdigest()[:24]
    runtime_mission = missions.get(mission_id)
    if runtime_mission is None or diagnostic_id in runtime_mission.diagnostics:
        return
    missions.record_diagnostic(mission_id, {
        "diagnostic_id": diagnostic_id, "study_mission_id": job.mission_id,
        "experiment_id": experiment_id, "variant_id": variant_id,
        "skill_sha256": admission["skill_sha256"], "skill_name": name,
        "task_id": task_id, "session_id": session_id, "tool_call_id": tool_call_id,
        "status": "observed",
    }, idempotency_key=diagnostic_id + ":" + hashlib.sha256(
        f"{session_id}\0{tool_call_id}".encode()).hexdigest()[:16])


def verified_failures(missions: MissionStore, *, study_mission_id: str, variant_id: str,
                      skill_sha256: str, max_missions: int = 100,
                      required: int = 2) -> list[dict[str, Any]]:
    """Return independent, artifact-backed failures after an unambiguous skill load."""
    artifacts = ArtifactStore(missions, missions.path.parent / "artifacts")
    failed = sorted(missions.list(status="failed"), key=lambda item: item.updated_at, reverse=True)
    observed = []
    for mission in failed[:max_missions]:
        if mission.constraints.get("study_job"):
            continue
        events = missions.events(mission.mission_id)
        loads = [(event.sequence, event.payload) for event in events
                 if event.event_type == "mission.diagnostic_recorded"
                 and str(event.payload.get("diagnostic_id", "")).startswith("skill-use:")]
        variants = {(payload.get("study_mission_id"), payload.get("variant_id")) for _, payload in loads}
        if variants != {(study_mission_id, variant_id)}:
            continue
        first_load = min(sequence for sequence, _ in loads)
        for event in events:
            verification = event.payload.get("verification") if event.event_type == "mission.verification_recorded" else None
            if (event.sequence <= first_load or not isinstance(verification, dict)
                    or verification.get("status") != "fail"
                    or verification.get("method") != "native-skill-outcome"
                    or verification.get("verifier_id") == verification.get("executor_id")
                    or not verification.get("evidence_artifact_ids")):
                continue
            evidence = verification["evidence_artifact_ids"]
            if not isinstance(evidence, list) or len(evidence) > 5:
                continue
            try:
                tagged = False
                for artifact_id in evidence:
                    artifacts.read_bytes_bounded(mission.mission_id, artifact_id, max_bytes=1_000_000)
                    artifact = artifacts.get(mission.mission_id, artifact_id)
                    tagged |= (artifact.metadata.get("variant_id") == variant_id
                               and artifact.metadata.get("skill_sha256") == skill_sha256)
            except (OSError, MissionStoreError):
                continue
            if not tagged:
                continue
            observed.append({"mission_id": mission.mission_id,
                             "verification_id": verification["verification_id"],
                             "verifier_id": verification["verifier_id"],
                             "evidence_artifact_ids": evidence})
            break
        if len(observed) >= required:
            break
    return observed
