# ZIP v12 — transferência positiva, canário sem nota

O ensaio seguiu o [pré-registro v12](NARA_ZIP_V12_CLOUD_EXECUTOR_PREREGISTRATION_2026-12-06.md)
em um perfil temporário. O runner preparou um congelamento novo de SHA-256
`c8841e8f6ca0270955cc78df7f47b294558598a634b5c1e8697627897ef8074e`,
pois a pasta de execução mudou. Os casos, oráculos, modelos e critérios do
pré-registro não foram alterados. O preparo validou o oráculo sem chamadas
Cloud. A candidata `02cd8c3f25b089d323dc` saiu de uma chamada da professora
`gpt-oss:120b-cloud`, com 2.881 tokens de entrada e 425 de saída reportados.

| Etapa | Baseline | Candidata |
| --- | ---: | ---: |
| Prática | — | 1/1 |
| Transferência reservada | 0/1 | 1/1 |
| Canário disjunto | sem nota | não executada |

O limite de 12 chamadas do executor foi atingido ao iniciar o baseline do
canário; o medidor recusou três tentativas adicionais com HTTP 429. O
avaliador registrou esse braço como `unscored`. Houve 13 chamadas Cloud
aceitas ao todo (uma professora e 12 executor), 37.969 tokens de entrada e
1.337 de saída reportados. Os pedidos reservaram 180.473 bytes. Nenhum
timeout do upstream foi registrado. O custo monetário não foi fornecido.

O ganho na transferência é observado, mas o canário v12 não comprova
generalização; nenhum skill foi promovido. O resultado local tem SHA-256
`dca7191827da1e0624aad578258383f6699d6c2b7dd75329243a2c16aebf12d8`;
o medidor do executor, SHA-256
`c9287362afde004656843db88cd49ecc71dd5d17aed0de4501c79b30753b3a4a`.
O canário v12 já foi exposto à tentativa do executor e não será reutilizado
como prova nova. O [v13](NARA_ZIP_V13_CANARY_PREREGISTRATION_2026-12-07.md)
congela um caso disjunto e testa a mesma candidata sem outra geração.
