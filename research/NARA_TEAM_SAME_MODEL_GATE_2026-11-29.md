# Equipe local com o mesmo modelo — 29/11/2026

## Protocolo e descoberta

Usei os dois casos e o verificador já congelados em
`evals/dynamic_team_live/cases.py` e `run.py`: margem de oferta e reposição.
Líder e dois workers usaram `qwen3.5:4b` via Ollama local, digest
`7f3251fa6878…`, em perfis descartáveis. O perfil normal da Nara também
configura Ollama/`qwen3.5:4b` como modelo principal e de delegação; nenhum
segredo foi lido para esta medição. O catálogo Legião local foi consultado.

A bancada anterior colocava o texto completo do especialista no **goal** do
worker. O dispatch nativo da Nara o coloca no **context**. Essa diferença
comprometia a fidelidade do ensaio, especialmente quando um prompt Legião
contém perguntas ou regras de conversa. A bancada agora chama o mesmo
`specialist_dispatch._bind_task` de produção para preparar cada tarefa, deixa
o goal intacto e registra o hash do contexto. O teste executa workers reais
com provedor falso e confirma que as instruções chegaram à chamada do filho.
O harness ainda invoca `delegate_task` diretamente, portanto não exercita o
hook `pre_tool_call` nem seu congelamento de idempotência; há testes separados
do dispatch nativo para isso. As execuções antigas e a nova usam os mesmos
casos e notas, mas **não são A/B intercambiáveis**, porque a posição do prompt
mudou. Relatórios gerados após a correção identificam o tipo de binding; a
execução abaixo começou antes da inclusão desse campo no relatório.

## Medições

Antes da correção do harness, duas repetições com a mesma configuração deram:

| Repetição | Caso | Direto | Equipe | Tempo direto/equipe | Tokens direto/equipe |
| --- | --- | ---: | ---: | ---: | ---: |
| A | margem | 2/3 | 2/3 | 19,3 / 56,9 s | 2.256 / 7.226 |
| A | reposição | 2/3 | 3/3 | 20,0 / 31,5 s | 1.820 / 3.897 |
| B | margem | 2/3 | 0/3 | 14,8 / 103,1 s | 1.564 / 7.734 |
| B | reposição | 2/3 | 2/3 | 17,1 / 48,9 s | 1.019 / 4.451 |

O ganho de 1 ponto em reposição apareceu uma vez e desapareceu na repetição.
Na segunda margem, a equipe respondeu “No que foi validado? No que mudou? O
que falta?” em vez do objeto JSON, apesar de os workers terem terminado.
Somando apenas as notas dessa preparação antiga, direto fez 8/12 critérios e
equipe 7/12, sempre com maior tempo e uso de tokens. A recomendação de
reposição que ganhou 3/3 veio como identificador com sublinhados, então a
nota não equivale a redação natural pronta para o usuário.

Com o binding nativo em `context`, a nova execução teve um timeout de 300 s
na margem, sem nota de equipe nem `outcome.json`; a resposta direta parcial
levou 144 s e **não entra** no agregado. Reposição terminou: direto 2/3 em
24,3 s e 1.229 tokens; equipe 2/3 em 37,4 s e 4.105 tokens. Não houve ganho
de qualidade e o custo aumentou. O relatório ficou `incomplete` e não pode
ser usado para promover a fase.

Recibo resumido e hashes de `report.json`, `direct.json` e `team.json` estão em
`research/evidence/NARA_TEAM_SAME_MODEL_GATE_2026-11-29.json`; traços integrais
permanecem em `/private/tmp/nara-team-quality-{qwen4b,context}-20261129-*`.

## Decisão

A Fase 5 continua **sem promoção** para esta combinação de modelo, catálogo e
hardware. O resolver escolheu `precificacao` na primeira subtarefa de margem,
mas não encontrou especialista claro para comunicação ou estoque; o modelo
foi usado por configuração/capacidade, sem prova de superioridade por categoria.
Uma equipe maior não deve ser selecionada automaticamente para essas contas
simples. O próximo ensaio precisa de tarefas representativas mais variadas,
orçamento comparável, verificador que também examine afirmações inventadas e
repetições suficientes para medir estabilidade. Uma melhoria de qualidade terá
de superar o direto no protocolo de binding corrigido, com tempo e tokens
registrados.
