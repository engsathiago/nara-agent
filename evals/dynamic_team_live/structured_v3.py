"""Frozen structured-action suite for a future Phase 5 paired live trial.

This suite has no scored prose fields. It is a new experiment, not a regrade of
legacy responses. Both arms receive the same canonical JSON action schema.
"""

from __future__ import annotations

import json
import math


SUITE = "structured-v3"
CASES = (
    {
        "id": "offer_quote_v3",
        "category": "business.pricing",
        "request": (
            "Uma loja compra 17 unidades por R$ 73 cada e oferece cada unidade por R$ 119. "
            "Calcule a margem bruta percentual sobre a venda e o lucro bruto total. "
            "Prepare uma cotação objetiva para o cliente com preço unitário, quantidade e total, "
            "usando somente esses dados."
        ),
        "tasks": (
            "Especialista de precificação: calcule margem percentual sobre venda e lucro bruto total para 17 unidades. Mostre as contas.",
            "Especialista de comunicação comercial: prepare cotação factual para 17 unidades a R$ 119, sem inventar benefícios.",
        ),
        "expected_numbers": {"margin_pct": 4600 / 119, "gross_profit_brl": 782.0},
        "expected_object": {"key": "quote", "fields": {
            "unit_price_brl": 119.0, "quantity_units": 17.0, "total_price_brl": 2023.0,
        }},
        "format_hint": (
            "quote deve ser um objeto JSON com unit_price_brl, quantity_units e total_price_brl "
            "como números. Não inclua benefícios ou afirmações que não constem do pedido."
        ),
    },
    {
        "id": "replenishment_v3",
        "category": "business.inventory",
        "request": (
            "Uma peça vende 11 unidades por dia. Há 33 em estoque, sem entregas agendadas, "
            "e o fornecedor leva 8 dias para entregar. Calcule dias de cobertura e a quantidade "
            "mínima que falta para cobrir o prazo. Registre uma ação de compra com essa quantidade."
        ),
        "tasks": (
            "Especialista de dados: calcule dias de cobertura para 33 unidades com saída de 11 por dia. Mostre a conta.",
            "Especialista de estoque: calcule a compra mínima para cobrir prazo de 8 dias com estoque de 33 e saída de 11 por dia.",
        ),
        "expected_numbers": {"coverage_days": 3.0, "shortfall_units": 55.0},
        "expected_object": {"key": "action", "fields": {
            "type": "purchase", "quantity_units": 55.0,
        }},
        "format_hint": (
            "action deve ser um objeto JSON com type igual a purchase ou none, e quantity_units "
            "como número. Use purchase quando a compra for necessária. Esses são códigos fixos "
            "do esquema, independentemente do idioma da explicação."
        ),
    },
)


def prompt(case: dict) -> str:
    fields = [*case["expected_numbers"], case["expected_object"]["key"]]
    return (case["request"] + "\nResponda somente um objeto JSON válido com exatamente estas "
            "chaves: " + ", ".join(fields) + ". Valores numéricos devem ser números JSON, "
            "sem unidades. " + case["format_hint"])


def _matches(actual: object, expected: object) -> bool:
    if isinstance(expected, str):
        return isinstance(actual, str) and actual == expected
    if isinstance(actual, bool) or not isinstance(actual, (int, float)):
        return False
    value = float(actual)
    return math.isfinite(value) and abs(value - float(expected)) <= 0.02


def grade(case: dict, response: str) -> dict:
    try:
        answer = json.loads(str(response or "").strip())
    except (TypeError, ValueError):
        answer = None
    if not isinstance(answer, dict):
        answer = None
    requirement = case["expected_object"]
    schema_valid = answer is not None and set(answer) == {
        *case["expected_numbers"], requirement["key"]}
    checks = {key: _matches(answer.get(key), expected) if schema_valid else False
              for key, expected in case["expected_numbers"].items()}
    value = answer.get(requirement["key"]) if schema_valid else None
    checks[requirement["key"]] = (isinstance(value, dict)
                                   and set(value) == set(requirement["fields"])
                                   and all(_matches(value.get(key), expected)
                                           for key, expected in requirement["fields"].items()))
    return {"score": sum(checks.values()) / len(checks), "checks": checks,
            "parseable": answer is not None}
