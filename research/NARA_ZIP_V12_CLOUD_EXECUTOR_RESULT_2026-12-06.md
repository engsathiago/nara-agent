# ZIP v12: execução completa, ganho zero

O [pré-registro](NARA_ZIP_V12_CLOUD_EXECUTOR_PREREGISTRATION_2026-12-06.md)
congelou um painel ZIP novo, os oráculos, a identidade do modelo e os limites
antes desta única inferência. Professora e executor usaram
`gpt-oss:120b-cloud` pelo proxy local. Baseline e candidata receberam a
mesma rota, temperatura `0.0`, ferramentas, contêiner e orçamento.

| Etapa | Nota |
|---|---:|
| Prática, candidata | 1/1 |
| Transferência, baseline | 1/1 |
| Transferência, candidata | 1/1 |
| Canário | Não executado |

O critério exigia transferência 0/1 → 1/1. Como o baseline acertou, houve
**empate e ganho zero**. A avaliação terminou normalmente em cerca de 15 s;
nenhum caso foi repetido, o canário não foi aberto e nenhuma skill foi
promovida. Isto demonstra que a bancada e a rota Cloud completaram estes
três braços, mas não demonstra aprendizado transferido.

O [recibo compacto](evidence/zip_v12_cloud_executor_2026-12-06/receipt.json)
registra o painel e os hashes das evidências. Foram 7 chamadas Cloud no
total: 1 da professora e 6 do executor. O proxy mediu **20.357 tokens de
entrada, 1.227 de saída e 93.811 bytes reservados antes dos envios**, com
0 bloqueios. Cada resposta reportou `gpt-oss:120b` enquanto a rota enviada
era `gpt-oss:120b-cloud`. O Ollama não informou custo monetário
(`cost_usd=null` no recibo da professora), então o valor em dinheiro fica
desconhecido. Os [usos por fase](evidence/zip_v12_cloud_executor_2026-12-06/total_usage.json),
[resultado nativo](evidence/zip_v12_cloud_executor_2026-12-06/result.json)
e 15 artefatos do avaliador foram arquivados por SHA-256.

O painel v12 foi observado e não pode servir como holdout novo. A hipótese
de ganho da candidata neste tipo de ZIP fica rejeitada para esta execução;
qualquer nova hipótese precisa de casos novos e critérios definidos antes
da inferência.
