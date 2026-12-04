"""Close a single-card chat mission against a file criterion supplied by the user."""

from __future__ import annotations

import json
import logging
import re

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import (
    Mission, MissionStatus, Receipt, Verification, VerificationStatus, load_contract,
)
from plugins.mission_control.effect_observers import observe_local_file_write
from plugins.mission_control.store import (
    IdempotencyConflictError, MissionStore, MissionStoreError, MissionVersionConflictError,
)
from plugins.mission_control.verification import VerificationService


_FILE_CRITERION = re.compile(
    r'o arquivo "(?P<path>/[^"\r\n\x00]+)" tenha SHA-256 (?P<sha256>[a-f0-9]{64})',
    re.IGNORECASE,
)
_VERIFIER = "chat-file-verifier"
_LOG = logging.getLogger(__name__)


def explicit_file_contract(criterion: str) -> dict[str, str] | None:
    match = _FILE_CRITERION.fullmatch(criterion)
    if match is None:
        return None
    return {"kind": "local_file_sha256_v1", "path": match["path"], "sha256": match["sha256"].lower()}


def _verify_completed_file(missions: MissionStore, mission: Mission) -> None:
    expected = mission.constraints.get("local_file_completion")
    if (not expected or len(mission.completion_criteria) != 1
            or mission.status not in {MissionStatus.RUNNING, MissionStatus.VERIFYING}
            or list(mission.task_states.values()) != ["done"]
            or expected != explicit_file_contract(mission.completion_criteria[0])):
        return
    task_id, = mission.task_states
    candidates = [row for row in mission.receipts.values()
                  if row["task_id"] == task_id and row["tool"] == "write_file"
                  and row.get("expected_effect", {}).get("path") == expected["path"]]
    if len(candidates) != 1 or candidates[0]["effect_status"] != "confirmed":
        return
    receipt = load_contract(candidates[0])
    if not isinstance(receipt, Receipt) or receipt.expected_effect != expected:
        return
    observation = observe_local_file_write(receipt, no_symlink_components=True)
    if observation is None:
        return

    artifacts = ArtifactStore(missions, missions.path.parent / "artifacts")
    verification_id = f"chat-file:{receipt.receipt_id}"
    evidence = artifacts.put_bytes(
        mission.mission_id,
        json.dumps({"summary": "Arquivo conferido e SHA-256 verificado.",
                    "mission_id": mission.mission_id, "task_id": task_id,
                    "receipt_id": receipt.receipt_id, **observation},
                   ensure_ascii=False, sort_keys=True).encode(),
        producer_id=_VERIFIER, media_type="application/json",
        metadata={"kind": "chat-file-completion", "receipt_id": receipt.receipt_id},
    )
    current = missions.get(mission.mission_id)
    if verification_id not in current.verifications:
        VerificationService(missions, artifacts).record(Verification(
            mission_id=mission.mission_id, verification_id=verification_id,
            criterion=mission.completion_criteria[0], verifier_id=_VERIFIER,
            executor_id=receipt.agent_id, status=VerificationStatus.PASS,
            evidence_artifact_ids=[evidence.artifact_id], method="local-file-sha256",
            explanation="Destination bytes match the digest supplied in the original chat request.",
        ))
        current = missions.get(mission.mission_id)
    if current.task_states != mission.task_states:
        # The board changed while the evidence was being read.
        return
    if current.status is MissionStatus.RUNNING:
        current = missions.transition(mission.mission_id, MissionStatus.VERIFYING, actor_id=_VERIFIER,
                                      idempotency_key=f"{verification_id}:verifying",
                                      expected_version=current.version)
    if current.status is MissionStatus.VERIFYING:
        missions.transition(mission.mission_id, MissionStatus.COMPLETED, actor_id=_VERIFIER,
                            idempotency_key=f"{verification_id}:completed", expected_version=current.version)


def reconcile_completed_file(missions: MissionStore, mission: Mission) -> None:
    try:
        _verify_completed_file(missions, mission)
    except (IdempotencyConflictError, MissionVersionConflictError):
        _LOG.debug("Concurrent file completion for mission %s", mission.mission_id)
    except (MissionStoreError, OSError) as exc:
        _LOG.warning("File completion deferred for mission %s (%s)",
                     mission.mission_id, type(exc).__name__)


def reconcile_completed_files(missions: MissionStore) -> None:
    for mission in missions.list():
        reconcile_completed_file(missions, mission)
