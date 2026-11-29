import pytest

from plugins.mission_control.study_oracles import _brief
from plugins.mission_control.study_curriculum_schema import resolve_curriculum
from plugins.mission_control.study_oracle_zip import validate_curriculum


def test_generated_seeds_compile_to_independent_archives():
    brief = _brief()
    spans = [{"id": "s", "text": "infolist returns member metadata"}]
    question = "Which ZipFile method returns member metadata records?"
    rows = [{"case_id": split, "group_id": split, "split": split,
             "payload": {"label": "case " + split, "content": "olá"}}
            for split in ("development", "transfer", "canary")]
    proposal = {"explanation_source_span_id": "s", "questions": [
        {"question": question, "answer": "infolist", "source_span_ids": ["s"]}],
        "cases": rows, "decline_reason": ""}
    package = resolve_curriculum(proposal, spans, brief["payload_schema"], brief["teaching_schema"],
                                 brief["case_compiler"])
    assert validate_curriculum({"curriculum": package, "source": {"spans": spans}})["accepted_cases"] == 3
    with pytest.raises(ValueError, match="unknown curriculum case compiler"):
        resolve_curriculum(proposal, spans, brief["payload_schema"], brief["teaching_schema"],
                           {**brief["case_compiler"], "sha256": "0" * 64})
    assert all(any(member["text"] == "olá" for member in row["payload"]["members"])
               for row in package["cases"])


def test_seed_projection_ignores_order_and_keeps_one_case_per_split():
    from plugins.mission_control.study_curriculum_schema import compile_zip_seeds
    rows = [{"case_id": f"{split}-{i}", "split": split, "group_id": f"{split}-{i}",
             "payload": {"label": f"{split}-{i}", "content": f"content-{i}"}}
            for split, count in (("development", 3), ("transfer", 2), ("canary", 3))
            for i in range(count)]
    projected = compile_zip_seeds(rows)
    assert projected == compile_zip_seeds(list(reversed(rows)))
    assert [row["case_id"] for row in projected] == ["development-0", "transfer-0", "canary-0"]
    extra = {**rows[0], "case_id": "extra", "payload": {"label": "extra", "content": "aaa"}}
    assert compile_zip_seeds([*rows, extra])[1:] == projected[1:]
    assert [r["split"] for r in projected] == ["development", "transfer", "canary"]
