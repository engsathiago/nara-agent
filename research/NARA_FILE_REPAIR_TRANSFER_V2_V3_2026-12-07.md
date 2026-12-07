# Transferência textual de correção de arquivo v2 e v3 — 07/12/2026

Após o v1 terminar 0–0 com limite de cinco chamadas, o v2 foi congelado no
commit `9d2fd1ab58` com um TSV novo, seis chamadas, orçamento de 180 s e o
mesmo modelo `qwen3.5:4b` (digest
`7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`).
O v3 foi congelado no commit `d285d3047f` antes de suas inferências, com
outro TSV e a ordem invertida. Dentro de cada caso, as variantes usaram o
mesmo endpoint, ferramentas `file,terminal`, perfil descartável, limite e
pontuação. Cada variante abriu sessão e diretório próprios; `--ignore-rules`
excluiu memórias e skills pré-carregadas. A candidata foi acrescentada ao
prompt como texto, não instalada como skill.

| Caso | Sem lição | Com lição | Delta |
| --- | --- | --- | --- |
| v2, baseline primeiro | arquivo correto, turno esgotou 6/6; nota 0 | arquivo correto, turno concluiu 6/6; nota 1 | +1 |
| v3, candidata primeiro | arquivo correto, turno concluiu; nota 1 | arquivo correto, turno concluiu; nota 1 | 0 |

A nota congelada exige simultaneamente saída do processo com código 0 e bytes
do arquivo iguais ao digest esperado. O v2 mostra melhora pontual de
**conclusão do turno**, não de exatidão dos bytes: ambas as variantes
produziram o arquivo correto, mas só a candidata finalizou sem esgotamento.
O v3 não repetiu o ganho. Não houve regressão observada nesses dois casos;
duas execuções por caso, uma por variante, não estabelecem ganho confiável.

Os resultados e pacotes com traces, prompts, saída do CLI e arquivos exatos
estão em
[`v2`](evidence/file_repair_transfer_v2_2026-12-07) e
[`v3`](evidence/file_repair_transfer_v3_2026-12-07). Os hashes dos arquivos
brutos foram conferidos contra cada `result.json`:

- v2 `result.json`: `bdcfe7766b78b56bed72b4968c3955a484772b41b638d7b5ad43149ffbca3be2`;
  `raw_runs.zip`: `4fc1ea714a13a74bcdf5a14d033bed1318ae05f7bacf2446ec68c1e750006bb8`;
- v3 `result.json`: `f39f41dcfd9e4a8ac8e46bf6d9bdaa954a7b73a30e65bee95bdddb031999f864`;
  `raw_runs.zip`: `9420c67d9586d63d58acdc28b5002950315e8d1a35e8ac1d99faf4fedc140c70`.

Nenhum desses ensaios usa uma candidata canônica do `LearningLab`, uma skill
nativa ou uma nova missão Kanban. A lição segue inativa. O próximo gate é
avaliar a candidata extraída de missão concluída pelo caminho nativo, em casos
reservados e com verificador independente, antes de qualquer promoção.
