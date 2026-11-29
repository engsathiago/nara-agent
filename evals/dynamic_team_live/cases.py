"""Frozen tasks and independent, deterministic checks for the live comparison."""

CASES = (
    {
        "id": "offer_margin",
        "category": "business.pricing",
        "request": (
            "Uma loja compra 12 unidades por R$ 80 cada e vende cada uma por R$ 125. "
            "Calcule a margem bruta percentual sobre a venda, o lucro bruto total em reais "
            "e escreva uma frase curta ao cliente explicando o preço."
        ),
        "tasks": (
            "Especialista de precificação: calcule a margem bruta percentual sobre a venda e o lucro bruto total para 12 unidades. Mostre as contas.",
            "Especialista de comunicação: escreva uma frase curta e clara ao cliente explicando o valor de uma oferta de 12 unidades a R$ 125 cada, sem inventar benefícios.",
        ),
        "expected_numbers": {"margin_pct": 36.0, "gross_profit_brl": 540.0},
        "expected_words": {"customer_message": ("125",)},
    },
    {
        "id": "replenishment",
        "category": "business.inventory",
        "request": (
            "Uma peça vende 7 unidades por dia. Há 28 em estoque, sem entregas já agendadas, "
            "e o fornecedor leva 6 dias para entregar. Calcule dias de cobertura e quantas "
            "unidades faltam para cobrir o prazo de entrega. Escreva uma recomendação curta."
        ),
        "tasks": (
            "Especialista de dados: calcule os dias de cobertura de 28 unidades com saída de 7 por dia. Mostre a conta.",
            "Especialista de estoque: com 7 unidades por dia e prazo de 6 dias, determine quantas unidades faltam se há 28 no estoque. Recomende uma ação curta.",
        ),
        "expected_numbers": {"coverage_days": 4.0, "shortfall_units": 14.0},
        "expected_words": {"recommendation": ("compr", "ped", "repor", "repos")},
    },
)
