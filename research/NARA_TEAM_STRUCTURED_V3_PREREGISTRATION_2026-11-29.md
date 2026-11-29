# Painel estruturado da equipe v3 — pré-registro, 29/11/2026

O estudo v2 de síntese, arquivado separadamente, revelou que o avaliador por palavras não reconhecia algumas recomendações acionáveis. As notas v2 permanecem congeladas. Este painel inaugura **outra** comparação: duas tarefas com números novos e campos JSON de decisão. A avaliação não lê prosa nem traduz verbos; confere números e objetos canônicos da cotação ou da ação de compra. Ela mede uma saída estruturada mais estreita do que uma recomendação livre. As duas variantes receberão o mesmo enunciado e o mesmo esquema.

Antes de qualquer chamada live para este painel, `evals/dynamic_team_live/structured_v3.py` foi congelado com SHA-256 `ebd289a987f13c77f957e119a32f21292c7e3010b98104ef5657edcbaeedb48a`. O teste fixa esse hash. O runner fixa esse hash antes da primeira chamada ao modelo, passa o valor aos workers e o confere após cada caso. O relatório usa o hash inicial; a exportação de recibo recusa alteração do arquivo versionado ou divergência do hash. O painel antigo continua como `legacy-v1`; nenhuma resposta antiga será reavaliada por v3.

Casos v3:

- `offer_quote_v3`: margem sobre venda, lucro total e cotação factual estruturada para 17 unidades;
- `replenishment_v3`: cobertura, falta mínima e ação de compra estruturada para 11 unidades/dia.

A ação é um objeto com `type` (`purchase` ou `none`) e `quantity_units`. A cotação é um objeto com preço unitário, quantidade e total. O avaliador rejeita campos extras nesses objetos, tipos inválidos e divergência numérica acima de 0,02. O uso de códigos fixos evita a ambiguidade das palavras naturais, mas não avalia a qualidade de uma explicação conversacional. O relatório deve conservar falhas, tempo e tokens por braço; nenhuma equipe é promovida só porque o novo avaliador existe.

Para executar um **novo** ensaio quando Ollama estiver livre, use um diretório de saída novo:

```sh
scripts/nara-python -m evals.dynamic_team_live.run --live --suite structured-v3 \
  --model qwen3.5:4b --worker-model qwen3.5:4b \
  --legiao-root /caminho/para/Legiao-Local \
  --output /caminho/novo/ensaio-v3 --receipt-dir /caminho/recibos
```

O gate de promoção continua exigindo qualidade superior e custo/tempo justificáveis em tarefas representativas, com workers verificados e sem ajuste do avaliador após observar as respostas. **Nenhum resultado live v3 está afirmado neste pré-registro.**
