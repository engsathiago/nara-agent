"""Extract a reusable lesson only from an observed, independently verified file repair."""

from __future__ import annotations

from plugins.mission_control.contracts import (
    EffectStatus, Mission, Receipt, Verification, VerificationStatus, load_contract,
)
from plugins.mission_control.file_completion import explicit_file_contract


def observed_file_repair(mission: Mission) -> tuple[list[str], list[str]] | None:
    """Recognize a wrong exact-byte write followed by the verified correction."""
    if len(mission.completion_criteria) != 1 or len(mission.task_states) != 1:
        return None
    expected = explicit_file_contract(mission.completion_criteria[0])
    if expected is None or mission.constraints.get("local_file_completion") != expected:
        return None
    task_id, status = next(iter(mission.task_states.items()))
    if status != "done":
        return None
    writes = [receipt for payload in mission.receipts.values()
              if isinstance(receipt := load_contract(payload), Receipt)
              and receipt.task_id == task_id and receipt.tool == "write_file"
              and receipt.effect_status is EffectStatus.CONFIRMED]
    correct = [receipt for receipt in writes if receipt.expected_effect == expected]
    if not correct:
        return None
    final = max(correct, key=lambda receipt: receipt.attempted_at)
    repaired = any(
        receipt.attempted_at < final.attempted_at
        and receipt.expected_effect.get("kind") == expected["kind"]
        and receipt.expected_effect.get("path") == expected["path"]
        and receipt.expected_effect.get("sha256") != expected["sha256"]
        for receipt in writes
    )
    if not repaired:
        return None
    proofs = [verification for payload in mission.verifications.values()
              if isinstance(verification := load_contract(payload), Verification)
              and verification.criterion == mission.completion_criteria[0]
              and verification.method == "local-file-sha256"
              and verification.status is VerificationStatus.PASS
              and verification.executor_id == final.agent_id]
    if not proofs:
        return None
    proof = max(proofs, key=lambda verification: verification.observed_at)
    steps = [
        "For an exact-byte local file task, use write_file with the requested path and content, preserving the specified final newline.",
        "Compare the file's SHA-256 with the requested digest; if it differs, correct the bytes with write_file before kanban_complete.",
        "Request kanban_complete only after the corrected write and retain the independent file verification evidence.",
    ]
    return steps, list(dict.fromkeys([*final.artifact_ids, *proof.evidence_artifact_ids]))
