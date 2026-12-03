"""Independent byte-oracle verification for an admitted native skill's output."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import (
    MissionStatus, Verification, VerificationStatus, load_contract,
)
from plugins.mission_control.evolution import EvolutionLab
from plugins.mission_control.store import MissionStore, MissionStoreError
from plugins.mission_control.verification import VerificationService


_MAX_BYTES = 1_000_000
_METHOD = "native-skill-outcome"

NATIVE_SKILL_VERIFY_SCHEMA = {
    "name": "nara_native_skill_verify",
    "description": (
        "Independently compare a mission output with its frozen native skill oracle. "
        "Use from a verifier session after the worker has registered its output artifact. "
        "The runtime supplies verifier identity; the stored artifact supplies executor identity."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "mission_id": {"type": "string", "minLength": 1},
            "criterion": {"type": "string", "minLength": 1},
            "observed_artifact_id": {"type": "string", "minLength": 1},
        },
        "required": ["mission_id", "criterion", "observed_artifact_id"],
        "additionalProperties": False,
    },
}


def freeze_oracle(missions: MissionStore, artifacts: ArtifactStore,
                  source_mission_id: str, artifact_id: str) -> dict[str, str]:
    """Freeze an independently verified expected artifact before the worker runs."""
    source = missions.get(source_mission_id)
    if source is None or source.status is not MissionStatus.COMPLETED:
        raise MissionStoreError("native skill oracle mission must be completed")
    artifact = artifacts.get(source_mission_id, artifact_id)
    if artifact is None:
        raise MissionStoreError("native skill oracle artifact is unknown")
    artifacts.read_bytes_bounded(source_mission_id, artifact_id, max_bytes=_MAX_BYTES)
    if not any(row.get("status") == "pass" and artifact_id in row.get("evidence_artifact_ids", [])
               and row.get("verifier_id") != artifact.producer_id
               for row in source.verifications.values()):
        raise MissionStoreError("native skill oracle artifact lacks independent verification")
    return {"mission_id": source_mission_id, "artifact_id": artifact_id,
            "sha256": artifact.sha256}


def _oracle_bytes(missions: MissionStore, artifacts: ArtifactStore, mission) -> tuple[dict, bytes]:
    ref = mission.constraints.get("native_skill_oracle")
    if not isinstance(ref, dict) or not all(ref.get(key) for key in ("mission_id", "artifact_id", "sha256")):
        raise MissionStoreError("mission has no frozen native skill oracle")
    expected = freeze_oracle(missions, artifacts, ref["mission_id"], ref["artifact_id"])
    if expected != ref:
        raise MissionStoreError("native skill oracle changed after mission creation")
    return ref, artifacts.read_bytes_bounded(ref["mission_id"], ref["artifact_id"], max_bytes=_MAX_BYTES)


def _single_skill_load(missions: MissionStore, mission_id: str) -> tuple[int, dict[str, Any]]:
    loads = [(event.sequence, event.payload) for event in missions.events(mission_id)
             if event.event_type == "mission.diagnostic_recorded"
             and str(event.payload.get("diagnostic_id", "")).startswith("skill-use:")]
    variants = {(row.get("study_mission_id"), row.get("variant_id"), row.get("skill_sha256"),
                 row.get("session_id"))
                for _, row in loads}
    if len(variants) != 1 or not loads:
        raise MissionStoreError("mission needs one unambiguous admitted skill load")
    return min(sequence for sequence, _ in loads), loads[0][1]


def _registration_sequence(missions: MissionStore, mission_id: str, artifact_id: str,
                           producer_id: str) -> int:
    return max((event.sequence for event in missions.events(mission_id)
                if event.event_type == "mission.artifact_registered"
                and event.payload.get("artifact", {}).get("artifact_id") == artifact_id
                and event.payload["artifact"].get("producer_id") == producer_id), default=0)


def _observed_bytes(missions: MissionStore, artifacts: ArtifactStore, mission_id: str,
                    artifact_id: str, executor_id: str, after_sequence: int) -> bytes:
    artifact = artifacts.get(mission_id, artifact_id)
    if artifact is None or artifact.producer_id != executor_id:
        raise MissionStoreError("observed output must belong to the executor")
    if _registration_sequence(missions, mission_id, artifact_id, executor_id) <= after_sequence:
        raise MissionStoreError("observed output must be registered after the skill load")
    return artifacts.read_bytes_bounded(mission_id, artifact_id, max_bytes=_MAX_BYTES)


def _evidence_payload(mission_id: str, criterion: str, oracle_ref: dict, observed_id: str,
                      observed_sha: str, binding: dict, matches: bool) -> dict:
    return {"schema": "native-skill-outcome-v1", "mission_id": mission_id,
            "criterion": criterion, "oracle": oracle_ref,
            "observed_artifact_id": observed_id, "observed_sha256": observed_sha,
            "study_mission_id": binding["study_mission_id"],
            "variant_id": binding["variant_id"], "skill_sha256": binding["skill_sha256"],
            "matches": matches}


def capture_runtime_output(missions: MissionStore, mission, *, tool_name: str,
                           session_id: str, tool_call_id: str, content: bytes):
    """Archive one configured real tool result under the runtime executor identity."""
    if (not mission.constraints.get("native_skill_oracle")
            or mission.constraints.get("native_skill_result_tool") != tool_name
            or not session_id or not tool_call_id or len(content) > _MAX_BYTES):
        return None
    try:
        _, binding = _single_skill_load(missions, mission.mission_id)
    except MissionStoreError:
        return None
    if binding.get("session_id") != session_id:
        return None
    artifacts = ArtifactStore(missions, missions.path.parent / "artifacts")
    return artifacts.put_bytes(
        mission.mission_id, content, producer_id=session_id,
        metadata={"kind": "native-skill-output", "tool": tool_name,
                  "tool_call_id": tool_call_id,
                  "criterion": mission.completion_criteria[0]})


def verify_ready_outputs(missions: MissionStore, *, max_missions: int = 100) -> dict[str, Any]:
    """On housekeeping, verify only unambiguous settled runtime outputs."""
    artifacts = ArtifactStore(missions, missions.path.parent / "artifacts")
    verified = []
    for mission in missions.list()[:max_missions]:
        if (mission.status not in {MissionStatus.RUNNING, MissionStatus.WAITING, MissionStatus.VERIFYING}
                or not mission.constraints.get("native_skill_oracle")
                or not mission.constraints.get("native_skill_result_tool")
                or len(mission.completion_criteria) != 1):
            continue
        try:
            first_load, binding = _single_skill_load(missions, mission.mission_id)
            executor_id = binding.get("session_id")
            if not executor_id or executor_id == "native-skill-verifier-service":
                continue
            candidates = []
            for event in missions.events(mission.mission_id):
                if event.sequence <= first_load or event.event_type != "mission.artifact_registered":
                    continue
                row = event.payload.get("artifact", {})
                metadata = row.get("metadata", {})
                if (row.get("producer_id") == executor_id
                        and metadata.get("kind") == "native-skill-output"
                        and metadata.get("tool") == mission.constraints["native_skill_result_tool"]
                        and metadata.get("criterion") == mission.completion_criteria[0]):
                    candidates.append((row["artifact_id"], metadata.get("tool_call_id")))
            if len(candidates) != 1:
                continue
            artifact_id, _ = candidates[0]
            settled = [receipt for receipt in mission.receipts.values()
                       if receipt.get("agent_id") == executor_id
                       and receipt.get("tool") == mission.constraints["native_skill_result_tool"]
                       and artifact_id in receipt.get("artifact_ids", [])
                       and receipt.get("effect_status") == "confirmed"]
            if len(settled) != 1:
                continue
            result = verify_native_skill_outcome(
                missions, artifacts, mission.mission_id, mission.completion_criteria[0], artifact_id,
                verifier_id="native-skill-verifier-service", executor_id=executor_id)
            if result.verification_id in mission.verifications:
                continue
            verified.append({"mission_id": mission.mission_id, "status": result.status.value,
                             "verification_id": result.verification_id})
        except (MissionStoreError, OSError, ValueError):
            continue
    return {"verified": verified}


def verify_native_skill_outcome(missions: MissionStore, artifacts: ArtifactStore,
                                mission_id: str, criterion: str, observed_artifact_id: str,
                                *, verifier_id: str, executor_id: str) -> Verification:
    mission = missions.get(mission_id)
    if mission is None or criterion not in mission.completion_criteria:
        raise MissionStoreError("unknown mission or completion criterion")
    if mission.status not in {MissionStatus.RUNNING, MissionStatus.WAITING,
                              MissionStatus.VERIFYING, MissionStatus.FAILED}:
        raise MissionStoreError("native skill outcome requires an active or failed mission")
    if verifier_id == executor_id:
        raise MissionStoreError("verifier must differ from executor")
    oracle_ref, expected = _oracle_bytes(missions, artifacts, mission)
    first_load, binding = _single_skill_load(missions, mission_id)
    observed = _observed_bytes(missions, artifacts, mission_id, observed_artifact_id,
                               executor_id, first_load)
    artifact = artifacts.get(mission_id, observed_artifact_id)
    payload = _evidence_payload(mission_id, criterion, oracle_ref, observed_artifact_id,
                                artifact.sha256, binding, observed == expected)
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    verification_id = "native-skill:" + hashlib.sha256(serialized).hexdigest()[:24]
    existing = mission.verifications.get(verification_id)
    if existing is not None:
        if existing.get("verifier_id") != verifier_id or existing.get("executor_id") != executor_id:
            raise MissionStoreError("native skill verification identity changed on replay")
        result = load_contract(existing)
        if not isinstance(result, Verification):
            raise MissionStoreError("stored native skill verification is invalid")
    else:
        if mission.status is MissionStatus.FAILED:
            raise MissionStoreError("new outcome verification cannot be added to a failed mission")
        experiment = binding.get("experiment_id")
        if not experiment or EvolutionLab.open_default().active_variant(experiment) != binding["variant_id"]:
            raise MissionStoreError("admitted skill variant is no longer active")
        evidence = artifacts.put_bytes(
            mission_id, serialized, producer_id=verifier_id, media_type="application/json",
            metadata={"variant_id": binding["variant_id"],
                      "skill_sha256": binding["skill_sha256"]})
        result = Verification(
            verification_id=verification_id, mission_id=mission_id, criterion=criterion,
            verifier_id=verifier_id, executor_id=executor_id,
            status=VerificationStatus.PASS if payload["matches"] else VerificationStatus.FAIL,
            evidence_artifact_ids=[evidence.artifact_id], method=_METHOD,
            explanation="observed bytes match frozen oracle" if payload["matches"]
                        else "observed bytes differ from frozen oracle",
        )
        VerificationService(missions, artifacts).record(result)
    if result.status is VerificationStatus.FAIL and missions.get(mission_id).status is not MissionStatus.FAILED:
        missions.transition(mission_id, MissionStatus.FAILED, actor_id=verifier_id,
                            reason="native skill output differs from frozen oracle")
    return result


def verify_native_skill_tool(mission_id: str, criterion: str, observed_artifact_id: str,
                             *, session_id: str = "", **_: Any) -> dict[str, Any]:
    """Expose the byte comparison to a separate runtime verifier without model-supplied identities."""
    verifier_id = str(session_id or "").strip()
    if not verifier_id or any(not isinstance(value, str) or not value.strip()
                              for value in (mission_id, criterion, observed_artifact_id)):
        return {"status": "refused", "reason": "runtime verifier and artifact identifiers are required"}
    missions = MissionStore.open_default()
    artifacts = ArtifactStore(missions, missions.path.parent / "artifacts")
    try:
        observed = artifacts.get(mission_id, observed_artifact_id)
        if observed is None:
            raise MissionStoreError("observed artifact is unknown")
        result = verify_native_skill_outcome(
            missions, artifacts, mission_id, criterion, observed_artifact_id,
            verifier_id=verifier_id, executor_id=observed.producer_id)
    except (MissionStoreError, OSError, ValueError) as exc:
        return {"status": "refused", "reason": str(exc), "mission_id": mission_id}
    return {"status": result.status.value, "mission_id": mission_id,
            "verification_id": result.verification_id,
            "evidence_artifact_ids": result.evidence_artifact_ids}


def attested_failure(missions: MissionStore, artifacts: ArtifactStore, mission,
                     verification: dict, artifact_id: str) -> bool:
    """Re-derive the failed comparison; metadata alone is never sufficient."""
    if verification.get("method") != _METHOD or verification.get("status") != "fail":
        return False
    evidence = artifacts.get(mission.mission_id, artifact_id)
    if evidence is None or evidence.producer_id != verification.get("verifier_id"):
        return False
    try:
        payload = json.loads(artifacts.read_bytes_bounded(
            mission.mission_id, artifact_id, max_bytes=_MAX_BYTES))
        if (not isinstance(payload, dict) or payload.get("schema") != "native-skill-outcome-v1"
                or payload.get("matches") is not False):
            return False
        oracle_ref, expected = _oracle_bytes(missions, artifacts, mission)
        first_load, binding = _single_skill_load(missions, mission.mission_id)
        observed_id = payload["observed_artifact_id"]
        observed = _observed_bytes(missions, artifacts, mission.mission_id, observed_id,
                                   verification["executor_id"], first_load)
        if (_registration_sequence(missions, mission.mission_id, artifact_id,
                                   verification["verifier_id"])
                <= _registration_sequence(missions, mission.mission_id, observed_id,
                                          verification["executor_id"])):
            return False
        recorded = artifacts.get(mission.mission_id, observed_id)
        return (expected != observed and payload == _evidence_payload(
            mission.mission_id, verification["criterion"], oracle_ref, observed_id,
            recorded.sha256, binding, False)
            and evidence.metadata.get("variant_id") == binding["variant_id"]
            and evidence.metadata.get("skill_sha256") == binding["skill_sha256"])
    except (KeyError, TypeError, ValueError, OSError, MissionStoreError):
        return False
