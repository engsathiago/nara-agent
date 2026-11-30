"""A frozen procedure contract rejects schema drift before terminal practice."""

import json

import pytest

from plugins.mission_control.study_procedure_contract import check_procedure, validate_contract
from plugins.mission_control.study_jobs import freeze_protocol
from tests.plugins.mission_control.test_learning_study import _model
from tests.plugins.mission_control.test_study_jobs import command

pytest_plugins = ["tests.plugins.mission_control.test_study_jobs"]


CONTRACT = {"artifact": "manifest.json",
            "output_fields": ["files", "total_file_bytes", "directory_count"],
            "ordered_field": "files"}


def test_procedure_preflight_rejects_wrong_schema_and_missing_order():
    bad = ["Sort file paths alphabetically.",
           "Construct a dictionary containing sorted_paths, total_file_bytes, and directory_count.",
           "Write manifest.json."]
    result = check_procedure(bad, CONTRACT)
    assert result["passed"] is False and result["checks"] == {
        "schema": False, "ordering": False, "artifact": True}
    good = ["Construct JSON object with files, total_file_bytes, and directory_count.",
            "Sort files lexicographically.", "Write manifest.json."]
    assert check_procedure(good, CONTRACT)["passed"] is True
    with pytest.raises(ValueError, match="ordered_field"):
        validate_contract({**CONTRACT, "ordered_field": "unknown"})


def test_generated_curriculum_rejects_ignored_procedure_contract(tmp_path):
    spec = {"objective": "Study ZIP metadata", "domains": ["docs.python.org"],
            "curriculum": {}, "procedure_contract": CONTRACT}
    with pytest.raises(ValueError, match="procedure contract"):
        freeze_protocol(tmp_path, spec)


def test_study_job_revises_procedure_before_reserved_transfer(job_profile, capsys):
    _, parser, registry, plan, spec, path, ctx, calls, _ = job_profile
    spec["procedure_contract"] = CONTRACT
    spec["max_attempts"] = 2
    path.write_text(json.dumps(spec), encoding="utf-8")
    def adaptive(**kwargs):
        number = len(calls)
        if number == 0:
            steps = ["inspect the pinned commit and write sorted_paths to manifest.json"]
        else:
            steps = ["inspect the pinned commit and construct JSON object with files, "
                     "total_file_bytes, and directory_count",
                     "sort files lexicographically", "write manifest.json"]
        payload = {"name": "Inspect repository", "steps": [
            {"instruction": step, "source_span_id": "s0000"} for step in steps], "decline_reason": ""}
        return _model(payload, calls).complete_structured(**kwargs)

    ctx.llm.complete_structured = adaptive
    _, queued = command(ctx, parser, capsys, "study-enqueue", plan.gap_id,
                        "--protocol-file", str(path))
    from plugins.mission_control.study_checkpoint import read_checkpoint
    frozen = read_checkpoint(queued["constraints"]["protocol"])
    assert frozen["procedure_contract"] == CONTRACT
    _, result = command(ctx, parser, capsys, "study-work")
    assert result["status"] == "completed", result
    cycle = registry.study_cycle(queued["mission_id"])["result"]
    assert len(calls) == 2
    assert cycle["attempts"][0]["procedure_preflight"]["passed"] is False
    assert cycle["attempts"][0]["practice"] == []
    assert cycle["attempts"][1]["procedure_preflight"]["passed"] is True
    assert cycle["attempts"][1]["practice"][0]["score"] == 1
    assert cycle["holdout_started"] is True
    assert "HOLDOUT_PRIVATE_EXPECTATION" not in json.dumps(calls)
