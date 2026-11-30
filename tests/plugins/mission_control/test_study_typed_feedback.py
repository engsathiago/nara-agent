"""Development-only artifact type feedback can drive a new, tested procedure."""

import json

from nara_constants import reset_nara_home_override
from plugins.mission_control import register
from plugins.mission_control.study_development_feedback import artifact_shape_feedback, build_development_feedback
from tests.plugins.mission_control.test_learning_study import _model
from tests.plugins.mission_control.test_plugin import _Context
from tests.plugins.mission_control.test_study_cycle import _cycle_setup


def test_shape_feedback_describes_types_without_copying_case_values():
    raw = json.dumps({"observed": {"files": [{"name": "private-value", "size": 1}]},
                      "expected": {"files": ["private-value"]}})
    assert artifact_shape_feedback(raw) == {"mismatches": [
        {"field": "files", "expected": "array<string>", "observed": "array<object>"}]}
    assert artifact_shape_feedback("not JSON") is None
    assert artifact_shape_feedback(json.dumps({"observed": {"count": 2},
                                               "expected": {"count": 3}})) is None


def test_reserved_case_cannot_enter_development_feedback():
    practice = [{"case_id": "reserved", "case": {"private": "HOLDOUT_PRIVATE"},
                 "score": 0, "feedback": "failed"}]
    try:
        build_development_feedback(["step"], practice, ["development"], 1)
    except ValueError as exc:
        assert "reserved" in str(exc)
    else:
        raise AssertionError("reserved result was accepted as development feedback")


def test_typed_feedback_revises_procedure_before_reserved_evaluation(tmp_path, monkeypatch, capsys):
    home, token, parser, _, _, evaluator, argv = _cycle_setup(tmp_path, monkeypatch, capsys)
    evaluator.write_text(
        "import json, sys\nfrom pathlib import Path\n"
        "r=json.load(sys.stdin)\n"
        "steps=' '.join(r['candidate']['steps']) if r['candidate'] else ''\n"
        "passed='verify string entries' in steps\n"
        "observed={'files':['one']} if passed else {'files':[{'name':'one','size':1}]}\n"
        "expected={'files':['one']}\n"
        "Path('proof.json').write_text(json.dumps({'observed':observed,'expected':expected}))\n"
        "print(json.dumps({'score':float(passed),'artifact_paths':['proof.json'],"
        "'feedback':json.dumps({'observed':observed,'expected':expected})}))\n",
        encoding="utf-8")
    calls = []

    def generate(**kwargs):
        request = json.loads(kwargs["input"][0]["text"])
        rows = request.get("development_feedback", {}).get("cases", [])
        typed = rows and rows[0].get("artifact_shape", {}).get("mismatches", [])
        step = "verify string entries" if typed else "inspect the archive"
        payload = {"name": "Inspect archive", "steps": [
            {"instruction": step, "source_span_id": "s0001"}], "decline_reason": ""}
        return _model(payload, calls).complete_structured(**kwargs)

    try:
        ctx = _Context()
        ctx.llm = type("Model", (), {"complete_structured": staticmethod(generate)})()
        register(ctx)
        code = ctx.command["handler_fn"](parser.parse_args(argv))
        result = json.loads(capsys.readouterr().out)
        assert code == 0 and result["status"] == "completed"
        assert [row["score"] for attempt in result["attempts"] for row in attempt["practice"]] == [0, 1]
        feedback = json.loads(calls[1]["input"][0]["text"])["development_feedback"]
        assert feedback["cases"][0]["artifact_shape"]["mismatches"] == [
            {"field": "files", "expected": "array<string>", "observed": "array<object>"}]
        assert "HOLDOUT_PRIVATE_EXPECTATION" not in json.dumps(calls)
        assert result["holdout_started"] is True
        assert result["transfer"]["competence"]["passed"]
        assert not list((home / "skills").glob("nara-learned-*"))
    finally:
        reset_nara_home_override(token)
