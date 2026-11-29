"""Frozen structured benchmark and its real delegation path with a fake provider."""

import hashlib
import json
from pathlib import Path

import pytest

from evals.dynamic_team_live import structured_v3
from evals.dynamic_team_live.receipts import export_receipt
from evals.dynamic_team_live.run import (
    STRUCTURED_V3_SHA256, _prompt, frozen_suite_sha256, grade, run_case,
)
from tests.fakes.fake_llm_provider import FakeLLMServer, Text


def test_structured_action_rubric_is_language_independent_and_not_legacy_regrade():
    assert hashlib.sha256(Path(structured_v3.__file__).read_bytes()).hexdigest() == STRUCTURED_V3_SHA256
    quote, stock = structured_v3.CASES
    assert {row["id"] for row in structured_v3.CASES}.isdisjoint(
        {"offer_margin", "replenishment"})
    assert "recommendation" not in stock["expected_numbers"]
    correct_quote = {"margin_pct": 4600 / 119, "gross_profit_brl": 782,
                     "quote": {"unit_price_brl": 119, "quantity_units": 17,
                               "total_price_brl": 2023}}
    assert grade(quote, json.dumps(correct_quote))["score"] == 1
    correct_stock = {"coverage_days": 3, "shortfall_units": 55,
                     "action": {"type": "purchase", "quantity_units": 55}}
    assert grade(stock, json.dumps(correct_stock))["score"] == 1
    assert "purchase" in _prompt(stock)
    assert "55" not in _prompt(stock)
    wrong = {**correct_stock, "action": {"type": "none", "quantity_units": 55}}
    assert grade(stock, json.dumps(wrong))["checks"]["action"] is False
    wrong = {**correct_stock, "action": {"type": "purchase", "quantity_units": 54}}
    assert grade(stock, json.dumps(wrong))["checks"]["action"] is False
    wrong = {**correct_stock, "action": {"type": "purchase", "quantity_units": 55,
                                           "claim": "unverified"}}
    assert grade(stock, json.dumps(wrong))["checks"]["action"] is False
    wrong = {**correct_quote, "invented_benefit": "premium quality"}
    assert grade(quote, json.dumps(wrong))["score"] == 0
    assert grade(stock, "Buy 55 units immediately")["score"] == 0


def test_frozen_suite_rejects_change_between_start_and_end(tmp_path, monkeypatch):
    copy = tmp_path / "structured_v3.py"
    copy.write_bytes(Path(structured_v3.__file__).read_bytes())
    monkeypatch.setattr(structured_v3, "__file__", str(copy))
    at_start = frozen_suite_sha256(structured_v3.SUITE)
    assert at_start == STRUCTURED_V3_SHA256
    copy.write_bytes(copy.read_bytes() + b"\n# changed during inference\n")
    with pytest.raises(ValueError, match="source changed"):
        frozen_suite_sha256(structured_v3.SUITE)


def test_structured_suite_routes_both_arms_and_freezes_receipt(tmp_path):
    legiao = tmp_path / "legiao" / "data"
    legiao.mkdir(parents=True)
    agents = [{"id": "dados", "nome": "Dados", "categoria": "dados",
               "resumo": "cálculo cobertura estoque", "pedido": "calcule estoque",
               "orquestrador": False, "encadeia": []},
              {"id": "estoque", "nome": "Estoque", "categoria": "estoque",
               "resumo": "reposição compra inventário", "pedido": "planeje compra",
               "orquestrador": False, "encadeia": []}]
    commands = [{"name": row["id"], "description": row["resumo"],
                 "instructions": "ESPECIALISTA-" + row["id"]} for row in agents]
    (legiao / "agents.json").write_text(json.dumps({"agents": agents}), encoding="utf-8")
    (legiao / "commands.json").write_text(json.dumps({"commands": commands}), encoding="utf-8")
    answer = json.dumps({"coverage_days": 3, "shortfall_units": 55,
                         "action": {"type": "purchase", "quantity_units": 55}})
    case = structured_v3.CASES[1]
    with FakeLLMServer(default_text=answer, aux=lambda _request: Text(answer)) as server:
        result = run_case(case, tmp_path / "run" / case["id"], model="leader-model",
                          worker_model="worker-model", endpoint=server.base_url.removesuffix("/v1"),
                          legiao_root=legiao.parent)
    assert result["verified_team"]
    assert result["direct_score"] == result["team_score"] == 1
    # Receipt acceptance is tied to the versioned source bytes, not legacy case IDs.
    output = tmp_path / "run"
    source_hash = hashlib.sha256(Path(structured_v3.__file__).read_bytes()).hexdigest()
    rows = [{"case_id": row["id"], "verified_team": False,
             "error_type": "CaseTimeout", "timeout_seconds": 120}
            for row in structured_v3.CASES]
    (output / "report.json").write_text(json.dumps({"kind": "dynamic_team_live",
        "schema_version": 1, "suite": structured_v3.SUITE,
        "suite_source_sha256": source_hash, "cases": rows,
        "status": "incomplete", "models": {}, "case_timeout_seconds": 120}))
    receipt = export_receipt(output, tmp_path / "archive")
    assert json.loads(receipt.read_text())["suite_source_sha256"] == source_hash
    altered = json.loads((output / "report.json").read_text())
    altered["suite_source_sha256"] = "0" * 64
    (output / "report.json").write_text(json.dumps(altered))
    try:
        export_receipt(output, tmp_path / "archive")
    except ValueError as error:
        assert "source changed" in str(error)
    else:
        raise AssertionError("changed frozen suite source must be rejected")
