"""Close a single-card chat mission against a file criterion supplied by the user."""

from __future__ import annotations

import json
import logging
import re

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import (
    EffectStatus, Mission, MissionStatus, Receipt, Verification, VerificationStatus, load_contract,
)
from plugins.mission_control.effect_observers import observe_local_file_sha256, observe_local_file_write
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


def _single_card_file_contract(mission: Mission) -> dict[str, str] | None:
    expected = mission.constraints.get("local_file_completion")
    if (expected and len(mission.completion_criteria) == 1 and len(mission.task_states) == 1
            and mission.status in {MissionStatus.RUNNING, MissionStatus.VERIFYING}
            and expected == explicit_file_contract(mission.completion_criteria[0])):
        return expected
    return None


def _confirmed_file_write(mission: Mission, task_id: str, expected: dict[str, str]) -> Receipt | None:
    # A worker can correct a rejected write. Only an exact confirmed intent can
    # supply provenance, and a retry does not invalidate an earlier matching receipt.
    for row in mission.receipts.values():
        if (row["task_id"] == task_id and row["tool"] == "write_file"
                and row["effect_status"] == "confirmed" and row.get("expected_effect") == expected):
            receipt = load_contract(row)
            if isinstance(receipt, Receipt):
                return receipt
    return None


def file_completion_error(mission: Mission, task_id: str) -> str | None:
    expected = _single_card_file_contract(mission)
    if expected is None or task_id not in mission.task_states:
        return None
    path, digest = expected["path"], expected["sha256"]
    actual = observe_local_file_sha256(path, no_symlink_components=True)
    if actual is None:
        detail = "the destination could not be verified as a regular file on a symlink-free path"
    elif actual != digest:
        detail = f"observed SHA-256 {actual}"
    elif _confirmed_file_write(mission, task_id, expected) is None:
        detail = "there is no confirmed write_file receipt for the expected bytes"
    else:
        return None
    return (
        f'kanban_complete refused for "{path}": expected SHA-256 {digest}, but {detail}. '
        "The card is still open. Write the exact requested bytes with write_file "
        "(including the specified final newline, if any), then retry kanban_complete."
    )


def _verify_completed_file(missions: MissionStore, mission: Mission) -> None:
    expected = _single_card_file_contract(mission)
    if expected is None or list(mission.task_states.values()) != ["done"]:
        return
    if any(row["effect_status"] in {EffectStatus.PENDING, EffectStatus.UNKNOWN}
           for row in mission.receipts.values()):
        # kanban_complete's board callback can run before its post-tool receipt
        # settles. A crash in that window must not leave a terminal mission
        # with an unresolved effect hidden from the Office reconciliation UI.
        return
    task_id, = mission.task_states
    receipt = _confirmed_file_write(mission, task_id, expected)
    if receipt is None:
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
