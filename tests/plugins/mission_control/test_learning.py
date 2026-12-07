from __future__ import annotations

import pytest

from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
from nara_constants import reset_nara_home_override, set_nara_home_override
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.consolidation import MissionConsolidator
from plugins.mission_control.contracts import Mission, Receipt
from plugins.mission_control.learning import LearningLab
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService
from tools.skills_tool import find_all_skills


def _completed_mission(tmp_path, *, intention="write a report atomically"):
    missions = MissionStore(tmp_path / "missions.db")
    missions.create(Mission(
        mission_id="mission-a", objective="write report safely",
        completion_criteria=["report hash matches"],
    ))
    receipts = ReceiptStore(missions)
    receipt = receipts.prepare(Receipt(
        receipt_id="write", mission_id="mission-a", task_id="task-a",
        intention=intention, agent_id="worker-a", tool="file.atomic_write",
        target="report-a.txt", idempotency_key="write-a",
    ))
    artifacts = ArtifactStore(missions, tmp_path / "artifacts")
    artifact = artifacts.put_bytes("mission-a", b"report-a", producer_id="worker-a")
    receipts.settle(
        "mission-a", receipt.receipt_id, "confirmed", artifact_ids=[artifact.artifact_id],
        idempotency_key="write-a-confirmed",
    )
    verifier = VerificationService(missions, artifacts)
    verifier.verify_artifact(
        "mission-a", "report hash matches", artifact.artifact_id,
        verifier_id="judge-a", executor_id="worker-a", verification_id="verify-a",
    )
    missions.transition("mission-a", "planned")
    missions.transition("mission-a", "running")
    missions.transition("mission-a", "verifying")
    missions.transition("mission-a", "completed")
    return missions


def test_generic_runtime_receipt_is_skipped_even_with_passing_verification(tmp_path):
    missions = _completed_mission(tmp_path, intention="execute tool file.atomic_write")
    memory = TemporalMemoryStore(tmp_path / "memory.db")
    lab = LearningLab(missions, memory, tmp_path / "candidates", tmp_path / "skills")
    consolidator = MissionConsolidator(missions, lab, tmp_path / "consolidation.db")

    report = consolidator.run_once()

    assert report["created"] == []
    assert report["skipped"] == [{
        "mission_id": "mission-a", "reason": "verified mission contains no reusable observed procedure",
    }]
    assert consolidator.status()["processed"]["skipped"] == 1
    assert not list((tmp_path / "candidates").glob("*.json"))


def test_reject_inactive_candidate_blocks_later_evaluation_and_promotion(tmp_path):
    missions = _completed_mission(tmp_path)
    memory = TemporalMemoryStore(tmp_path / "memory.db")
    lab = LearningLab(missions, memory, tmp_path / "candidates", tmp_path / "skills")
    candidate = lab.extract("mission-a")

    rejected = lab.reject(candidate.candidate_id, reason="Generic for this task")

    assert rejected.status == "rejected"
    assert memory.get(f"procedure:{candidate.candidate_id}")["status"] == "rejected"
    assert lab.reject(candidate.candidate_id, reason="Generic for this task").status == "rejected"
    with pytest.raises(ValueError, match="different reason"):
        lab.reject(candidate.candidate_id, reason="Replace the recorded reason")
    with pytest.raises(ValueError, match="cannot be evaluated"):
        lab.evaluate_transfer(candidate.candidate_id, [{"case_id": "holdout"}],
                              lambda _procedure, _case: 1.0, development_case_ids=set())
    with pytest.raises(ValueError, match="cannot be promoted"):
        lab.promote(candidate.candidate_id)
    assert not list((tmp_path / "skills").rglob("SKILL.md"))


def test_verified_mission_becomes_inactive_candidate_then_transfers(tmp_path):
    missions = _completed_mission(tmp_path)
    memory = TemporalMemoryStore(tmp_path / "memory.db")
    lab = LearningLab(missions, memory, tmp_path / "candidates", tmp_path / "skills")

    candidate = lab.extract("mission-a", name="atomic report write")
    before = memory.get(f"procedure:{candidate.candidate_id}")
    report = lab.evaluate_transfer(
        candidate.candidate_id,
        [
            {"case_id": "development-a", "requires": "unseen"},
            {"case_id": "holdout-b", "requires": "file.atomic_write"},
        ],
        lambda procedure, case: (
            1.0 if procedure and case["requires"] in " ".join(procedure.steps) else 0.0),
        development_case_ids={"development-a"},
    )
    skill_path = lab.promote(candidate.candidate_id)

    assert before["status"] == "candidate"
    assert report["holdout_case_ids"] == ["holdout-b"]
    assert report["passed"] is True
    assert (skill_path / "SKILL.md").exists()
    assert memory.get(f"procedure:{candidate.candidate_id}")["status"] == "active"


def test_regression_prevents_promotion_and_rollback_disables_skill(tmp_path):
    missions = _completed_mission(tmp_path)
    memory = TemporalMemoryStore(tmp_path / "memory.db")
    lab = LearningLab(missions, memory, tmp_path / "candidates", tmp_path / "skills")
    candidate = lab.extract("mission-a", name="atomic report write")
    lab.evaluate_transfer(
        candidate.candidate_id,
        [{"case_id": "holdout-b"}],
        lambda procedure, _case: 1.0 if procedure else 0.0,
        development_case_ids=set(),
    )
    skill_path = lab.promote(candidate.candidate_id)
    disabled = lab.rollback(candidate.candidate_id)

    assert not skill_path.exists()
    assert disabled.name.endswith(".disabled")
    assert memory.get(f"procedure:{candidate.candidate_id}")["status"] == "rejected"


def test_failed_memory_promotion_leaves_no_loadable_skill(tmp_path, monkeypatch):
    missions = _completed_mission(tmp_path)
    memory = TemporalMemoryStore(tmp_path / "memory.db")
    lab = LearningLab(missions, memory, tmp_path / "candidates", tmp_path / "skills")
    candidate = lab.extract("mission-a", name="atomic report write")
    lab.evaluate_transfer(
        candidate.candidate_id, [{"case_id": "holdout-b"}],
        lambda procedure, _case: 1.0 if procedure else 0.0,
        development_case_ids=set(),
    )

    def fail_promotion(_memory_id):
        raise RuntimeError("memory store unavailable")

    original_promote = memory.promote
    monkeypatch.setattr(memory, "promote", fail_promotion)
    with pytest.raises(RuntimeError, match="memory store unavailable"):
        lab.promote(candidate.candidate_id)
    assert not list(lab.skill_root.rglob("SKILL.md"))
    assert memory.get(f"procedure:{candidate.candidate_id}")["status"] == "candidate"
    monkeypatch.setattr(memory, "promote", original_promote)
    assert (lab.promote(candidate.candidate_id) / "SKILL.md").is_file()


def test_rollback_removes_skill_from_runtime_discovery(tmp_path, monkeypatch):
    home = tmp_path / "profile"
    home.mkdir()
    monkeypatch.setenv("NARA_HOME", str(home))
    token = set_nara_home_override(home)
    try:
        missions = _completed_mission(home)
        memory = TemporalMemoryStore(home / "memory.db")
        lab = LearningLab(missions, memory, home / "candidates", home / "skills")
        candidate = lab.extract("mission-a", name="atomic report write")
        lab.evaluate_transfer(
            candidate.candidate_id, [{"case_id": "holdout-b"}],
            lambda procedure, _case: 1.0 if procedure else 0.0,
            development_case_ids=set(),
        )
        skill_path = lab.promote(candidate.candidate_id)
        assert skill_path.name in {skill["name"] for skill in find_all_skills()}
        disabled = lab.rollback(candidate.candidate_id)
        assert disabled.is_dir()
        assert skill_path.name not in {skill["name"] for skill in find_all_skills()}
    finally:
        reset_nara_home_override(token)
