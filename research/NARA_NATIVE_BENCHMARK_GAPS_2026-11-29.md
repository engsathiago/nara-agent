# Falhas nativas como lacunas auditadas — 29/11/2026

A bancada `evals/native_agent_model_benchmark/` executou três casos ZIP com
`qwen3.5:4b`. Todos foram avaliados com recibo e trace real de terminal e
obtiveram `native_score=0`. O importador offline
`evals/native_agent_model_benchmark/import_gaps.py` reaudita protocolo,
solicitações, saídas e hashes antes de escrever. Cada par caso/modelo com
falha medida gera uma lacuna no `CompetenceRegistry` e um ZIP de evidência.
Timeout e tentativa sem recibo ficam sem nota e não são importados como
falha. Repetir a importação é idempotente.

No perfil descartável `/private/tmp/nara-native-model-20261129-b/competence-profile`,
a consulta direta ao banco confirmou três lacunas `open`, zero observações de
competência e zero ciclos de estudo. Há três artefatos. A amostra possui
protocolo SHA-256 `0b674fd56ea115ecac82e18c7ab40746e408bf53070bc44ce4e0c8ab8f7d1c8e`
e resumo SHA-256 `61016d000e8fe85bac0a09ecf520a299c70942a96aaab7fdff21c42fb7487091`.
Quatro testes focados do importador e da bancada passaram.

Este gate demonstra a ponte entre falha medida e fila isolada. Não demonstra
que a Nara aprendeu a tarefa, nem habilita estudo ou skills no perfil normal.
Um protocolo por categoria, fontes adequadas, prática, casos reservados e
ganho medido continuam requisitos antes de promover capacidade.
