import hashlib
import json

import pytest

from evals.dynamic_team_live.receipts import export_receipt


def test_export_verified_grades_and_unscored_timeout(tmp_path):
    output = tmp_path / "run"
    case = output / "offer_margin"
    case.mkdir(parents=True)
    hashes = {}
    grade = {"score": 0.5, "checks": {"a": True, "b": False}, "parseable": True}
    for name in ("direct.json", "team.json"):
        data = json.dumps({"completed": True, "grade": grade, "final_response": "private"})
        (case / name).write_text(data)
        hashes[name] = hashlib.sha256(data.encode()).hexdigest()
    rows = [{"case_id": case.name, "verified_team": True, "evidence_sha256": hashes},
            {"case_id": "replenishment", "verified_team": False, "error_type": "CaseTimeout",
             "timeout_seconds": 120}]
    report = {"schema_version": 1, "kind": "dynamic_team_live", "cases": rows,
              "status": "incomplete", "models": {}, "case_timeout_seconds": 120,
              "max_output_tokens": 384, "ollama_no_think": True}
    (output / "report.json").write_text(json.dumps(report))
    folder = tmp_path / "archive"
    path = export_receipt(output, folder)
    assert path.stem == hashlib.sha256(path.read_bytes()).hexdigest()
    assert path == export_receipt(output, folder)
    assert "private" not in path.read_text()
    receipt = json.loads(path.read_bytes())
    assert receipt["max_output_tokens"] == 384 and receipt["ollama_no_think"] is True
    completed, timed_out = receipt["cases"]
    assert completed["team"]["grade"] == grade
    assert timed_out["team"]["grade"] is None
    assert timed_out["direct"]["grade"] is None
    assert timed_out["error_type"] == "CaseTimeout"
    (case / "team.json").write_text("{}")
    with pytest.raises(ValueError, match="digest"):
        export_receipt(output, folder)
