"""Real delegation and receipt invariants for the opt-in live harness."""

import hashlib
import json

import pytest

from evals.dynamic_team_live.cases import CASES
from evals.dynamic_team_live.run import _specialist_tasks, grade, local_endpoint, run_case
from tests.fakes.fake_llm_provider import FakeLLMServer, Text


def test_grade_requires_parseable_evidence_and_all_frozen_claims():
    case = CASES[0]
    answer = {"margin_pct": 36, "gross_profit_brl": 540,
              "customer_message": "O preço de cada unidade é R$ 125."}
    assert grade(case, json.dumps(answer))["score"] == 1
    assert grade(case, "margem 36%, lucro 540, preço 125")["score"] == 0
    answer["gross_profit_brl"] = 450
    assert grade(case, json.dumps(answer))["score"] == pytest.approx(2 / 3)
    with pytest.raises(ValueError):
        local_endpoint("https://remote.example/api")


def test_live_harness_places_specialist_in_native_context_not_goal():
    instructions = "ESPECIALISTA-CONGELADO"
    digest = hashlib.sha256(instructions.encode()).hexdigest()

    class Resolver:
        def resolve(self, _task, *, category, **_kwargs):
            assert category == CASES[0]["category"]
            return {"selected": {"source": "legiao", "specialist_id": "precificacao",
                                 "prompt_hash": digest}, "decision_id": "decision-1", "model": {}}

        def load_selected(self, _source, _specialist_id):
            return {"instructions": instructions, "prompt_hash": digest}

    tasks, receipts = _specialist_tasks(CASES[0], Resolver())
    assert len(tasks) == len(receipts) == 2
    for task, receipt in zip(tasks, receipts):
        assert CASES[0]["request"] in task["context"]
        assert instructions not in task["goal"]
        assert instructions in task["context"]
        assert "[End Nara specialist instructions]" in task["context"]
        assert receipt["context_sha256"] == hashlib.sha256(task["context"].encode()).hexdigest()


def test_real_parent_child_route_and_legiao_receipts(tmp_path):
    legiao = tmp_path / "legiao" / "data"
    legiao.mkdir(parents=True)
    agents = [{"id": "precificacao", "nome": "Precificação", "categoria": "precificação",
               "resumo": "especialista preço margem venda custo", "pedido": "calcule preço margem",
               "orquestrador": False, "encadeia": []},
              {"id": "comunicacao", "nome": "Comunicação", "categoria": "comunicação",
               "resumo": "frase cliente comunicação oferta", "pedido": "escreva frase cliente",
               "orquestrador": False, "encadeia": []}]
    commands = [{"name": row["id"], "description": row["resumo"],
                 "instructions": "ESPECIALISTA-" + row["id"]} for row in agents]
    (legiao / "agents.json").write_text(json.dumps({"agents": agents}), encoding="utf-8")
    (legiao / "commands.json").write_text(json.dumps({"commands": commands}), encoding="utf-8")
    answer = json.dumps({"margin_pct": 36, "gross_profit_brl": 540,
                         "customer_message": "O preço é R$ 125 por unidade."})
    with FakeLLMServer(default_text=answer, aux=lambda _request: Text(answer)) as server:
        endpoint = server.base_url.removesuffix("/v1")
        result = run_case(CASES[0], tmp_path / "evidence", model="leader-model",
                          worker_model="worker-model", endpoint=endpoint,
                          legiao_root=legiao.parent, max_output_tokens=384,
                          ollama_no_think=True)
        requests = server.main_requests() + server.aux_requests()
    assert result["verified_team"], result
    assert result["direct_score"] == result["team_score"] == 1
    assert {row["model"] for row in requests} == {"leader-model", "worker-model"}
    bounded_requests = [row for row in requests if row.get("max_tokens") is not None]
    assert len(bounded_requests) >= 3
    assert {row["model"] for row in bounded_requests} == {"leader-model", "worker-model"}
    assert all(row.get("think") is False and row["max_tokens"] == 384 for row in bounded_requests)
    worker_requests = [row for row in requests if row["model"] == "worker-model"]
    assert any("ESPECIALISTA-precificacao" in json.dumps(row["messages"])
               for row in worker_requests)
    team = json.loads((tmp_path / "evidence" / "team.json").read_text())
    assert len(team["children"]) == 2
    assert all(row["route"]["backend"] == "nara-measured" for row in team["children"])
    assert all(row["specialist"]["source"] == "legiao"
               for row in team["specialist_decisions"])
    assert team["usage"]["api_calls"] >= 3
