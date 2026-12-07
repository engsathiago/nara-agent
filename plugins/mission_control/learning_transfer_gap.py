"""Turn a verified failed transfer into a durable competence gap."""

from __future__ import annotations

import json

from plugins.mission_control.competence import CompetenceRegistry
from plugins.mission_control.learning import LearningLab
from plugins.mission_control.study_execution import _archive


def record_transfer_gap(lab: LearningLab, candidate_id: str,
                        report: dict | None = None) -> dict:
    verified = lab.verified_evaluation(candidate_id, require_evidence=True)
    if report is not None and verified != report:
        raise ValueError("transfer evaluation changed before gap recording")
    if verified["passed"]:
        raise ValueError("passing transfer has no competence gap")
    candidate = lab.load(candidate_id)
    receipt_path, receipt_hash = _archive(lab, {
        "schema_version": 1,
        "kind": "learning_transfer_failure",
        "candidate": candidate.to_dict(),
        "evaluation": verified,
    })
    diagnosis = json.dumps({
        "candidate_id": candidate_id,
        "evaluator_sha256": verified["evaluator_sha256"],
        "holdout_case_ids": verified["holdout_case_ids"],
        "regressions": verified["regressions"],
        "below_minimum": verified["below_minimum"],
        "no_gain": verified["mean_delta"] <= 0,
    }, sort_keys=True, ensure_ascii=False)
    source_mission = candidate.mission_id if lab.missions.get(candidate.mission_id) else None
    registry = CompetenceRegistry(lab.missions.path.parent / "competence.db")
    gap = registry.record_gap(
        "learning.transfer_regression" if verified["regressions"] else "learning.transfer_no_gain",
        f"Improve transfer of {candidate.name}", diagnosis,
        impact=4 if verified["regressions"] else 3,
        source_mission_id=source_mission,
        evidence_artifact_ids=[f"sha256:{receipt_hash}"],
    )
    return {"gap_id": gap["gap_id"], "receipt_path": str(receipt_path),
            "receipt_sha256": receipt_hash}
