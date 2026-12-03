# Três especialistas cloud no workspace isolado — 03/12/2026

O ensaio usa a líder HTTP controlada e a delegação nativa da Nara. Três
rotas `ollama-cloud-workspace` recebem perfis de ferramentas diferentes:
`glm-5.3-flash:cloud` grava `spec.json`, `kimi-k2.7-code:cloud` recebe esse
arquivo e programa `converter.py`, e `minimax-m3.1-flash:cloud` recebe o
conversor, testa e deve entregar o código revisado junto com `report.json`.
O Mission Control verifica os arquivos por hash; o avaliador privado executa
casos independentes. O teste está em
`evals/workspace_handoff_live/cloud_three_stage.py` e é opt-in. As
capacidades dos modelos são declaradas na configuração do ensaio; o catálogo
cloud confirma nomes disponíveis, mas não atesta o modelo servido.

| Execução | Etapa 0 | Etapa 1 | Etapa 2 | Notas independentes |
| --- | --- | --- | --- | --- |
| a, limite 5 | concluída | erro antes da selagem | não iniciada | 1,0 |
| b, limite 5 | concluída | concluída | parcial: faltou `report.json` | 1,0; 1,0 |
| c, limite 8 | concluída | erro antes da selagem | não iniciada | 1,0 |

Na execução **b**, o terceiro modelo fez cinco chamadas, executou o teste
público e gravou o conversor revisado, mas atingiu o limite de iterações antes
de criar o relatório exigido. O estado `partial` foi preservado; o avaliador
não atribuiu nota à etapa. O replay da mesma identidade reproduziu esse
recibo sem nova inferência, o que verifica idempotência também para a entrega
parcial. Na execução **c**, o limite do ensaio subiu para oito iterações, mas
o segundo modelo falhou antes de selar o arquivo. Uma execução direta de
diagnóstico da mesma etapa havia concluído, indicando variação observada;
essas quatro tentativas não permitem atribuir uma taxa de confiabilidade
geral ao modelo.

Os containers das etapas concluídas ou parciais foram removidos; a consulta
ao daemon não encontrou containers Nara restantes. A credencial não apareceu
em 43, 54 e 43 arquivos dos três perfis, respectivamente. Os hashes dos
relatórios e o resumo dos recibos estão em
`research/evidence/NARA_CLOUD_THREE_STAGE_2026-12-03.json`. O custo financeiro
e a identidade servida não foram atestados. O gate de três especialistas reais,
o ganho de equipe frente a um agente e a seleção aprendida **permanecem
abertos**. Não há promoção de capacidade com base neste ensaio.
