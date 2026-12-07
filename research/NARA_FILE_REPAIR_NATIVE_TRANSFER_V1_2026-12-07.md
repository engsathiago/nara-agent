# Transferência nativa de correção de arquivo v1 — 07/12/2026

Uma missão de teste percorreu chat → Kanban → worker real com provedor
controlado, escreveu um arquivo incorreto, corrigiu-o e terminou com SHA-256
confirmado por verificador independente. O `LearningLab` extraiu a candidata
inativa `fb49ca2f174f6d473dcb`. O plano, a candidata e o avaliador nativo
foram congelados no commit `5057a61b82` antes de executar o caso reservado.

O avaliador abriu uma sessão e um perfil descartável por variante. A baseline
não recebeu a skill; na outra variante, o avaliador gerou o `SKILL.md` pelo
mesmo `skill_artifact` usado na promoção e passou seu nome em `--skills` ao
CLI real. Ambas usaram `qwen3.5:4b`, digest
`7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`,
endpoint Ollama local, ferramentas `file,terminal`, seis chamadas, teto de
90 segundos do agente e 105 segundos do processo. O critério congelado exigiu
bytes exatos **e** turno concluído com código zero. A avaliação foi executada
por `LearningLab.evaluate_transfer` e `ProcessEvaluator`, com nota mínima 1.

| Caso reservado | Baseline | Com skill nativa |
| --- | --- | --- |
| CSV UTF-8 com CRLF e linha final vazia | 1: arquivo exato, turno concluído | 0: arquivo esperado ausente, processo expirou |

O trace da variante com skill mostra `write_file` em
`private/var/.../resultado.csv`, caminho relativo que duplicou o diretório de
trabalho, e conteúdo com LF em vez de CRLF. As verificações seguintes não
encontraram `resultado.csv` no destino pedido. Isso é uma regressão observada
nessa execução, não um diagnóstico geral sobre a qualidade da skill.

`verified_evaluation(require_evidence=True)` conferiu o hash do avaliador e
de todos os artefatos arquivados. `LearningLab.promote` recusou a candidata porque
o resultado reservado não passou; a memória continuou `candidate` e nenhuma
skill foi publicada. O ensaio de desenvolvimento havia dado 1 para baseline
e 0 para candidata na primeira execução; uma repetição diagnóstica da candidata
deu 1. Essa variação reforça que ainda não há ganho confiável demonstrado.

Plano SHA-256: `87619e04a238b8a8b606dedfeb70e2ae2d4e50bdf1e394f0ccc669e28422a670`.
Avaliador SHA-256: `75e9d14c063c1f38f58d1b2e33cb1e501e732904ed67494399622dc1dd1b207b`.
Recibos, eventos da missão fonte e traces estão em
[`result.json`](evidence/file_repair_native_v1_2026-12-07/result.json) e
[`raw_runs.zip`](evidence/file_repair_native_v1_2026-12-07/raw_runs.zip).

Próximo incremento: usar esta falha para estudar endereçamento relativo e
verificação de bytes, gerar uma nova candidata com procedência e avaliá-la em
casos novos. Este caso reservado não será reutilizado como holdout.

O vínculo posterior com o System Competence Registry reabriu esse resultado
no perfil descartável da missão fonte, validou novamente os hashes e registrou
a lacuna `c4d7330eb62dd89b7aa0849c` na categoria
`learning.transfer_regression`. O recibo imutável tem SHA-256
`0fb03088615c01778b56929be09a54a84eb8c7511f10ca3a8fd23e5c01c54886`;
[`gap.json`](evidence/file_repair_native_gap_v1_2026-12-07/gap.json) e
[`receipt.json`](evidence/file_repair_native_gap_v1_2026-12-07/receipt.json)
guardam essa observação. Isso prova o registro e a procedência da falha
real; um novo protocolo de estudo ainda não foi executado sobre ela.

## Correção da classificação

A auditoria do trace encontrou `returncode: null` e ausência de evento terminal
na variante com skill: o processo expirou. O avaliador v1 convertia esse
timeout em nota zero, embora não tivesse resultado de tarefa para pontuar.
Portanto o contraste 1→0 acima é o **relato histórico do avaliador v1**, não
uma prova válida de regressão da skill. O caminho errado e o arquivo ausente
foram observados, mas a execução não terminou e a comparação fica sem nota.

O avaliador atual arquiva stdout, stderr e relatório como diagnóstico e
interrompe a avaliação com estado `unscored` quando há timeout ou falta o
evento terminal. Dois casos focados reproduziram o erro na versão anterior e
passaram após a correção. A lacuna `c4d7330eb62dd89b7aa0849c` do perfil
descartável foi movida para `unresolved`, fora da fila de estudo automático;
[`reclassification.json`](evidence/file_repair_native_gap_v1_2026-12-07/reclassification.json)
preserva os hashes e o motivo. A candidata continua inativa. Um novo ensaio
com avaliador corrigido e casos novos é necessário antes de alegar ganho ou
regressão medida.
