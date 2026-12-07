# Rechecagem local do worker com terminal isolado — 07/12/2026

Base: `31e53b7b52bd4c55ada4e5504ffdd89d88a45eea`. A bancada
`evals/scoped_memory_workers/routed_live.py` ainda declarava 32.768 tokens de
contexto, abaixo dos 64.000 exigidos pela rota scoped atual. O plano passou a
declarar esse mínimo e a conferir a janela informada pelo Ollama em `/api/show`.
O modelo local `qwen3.5:4b` informou 262.144 tokens nesta execução. Isso não
atesta o limite entregue em outras instalações.

O plano foi criado antes da execução em
`/private/tmp/nara-scoped-live-20261207-b/plan.json`, com uma tentativa de
desenvolvimento, sem holdout, promoção ou repetição. Líder HTTP controlada
acionou o `delegate_task` de produção. O filho usou o Qwen local real e o
terminal em um contêiner Docker do perfil Colima `nara-eval`, com a imagem
`python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`.
O registro concedido continha `{"values":[17,23,11],"unit":"items"}`; o
oráculo previamente fixado exigia o texto exato `51`.

Resultado: `summary: "51"`, `answer_verified: true` **no verificador da
bancada**, quatro requisições ao modelo e três chamadas/resultados de terminal.
O replay do mesmo envelope fez zero inferências novas. O Office apresentou
uma tarefa `done` e um lease `released`; nenhum contêiner próprio restou.
Os prompts do filho não incluíram as sentinelas do pai/host e a superfície
observada de ferramentas continha somente `terminal`. Todos os critérios da
fixture passaram. O campo `answer_verified: false` do recibo bruto do worker é
intencional: execução concluída não é verificação independente automática.

O [recibo compacto](evidence/NARA_SCOPED_LIVE_RECHECK_2026-12-07.json) fica no
repositório. Hashes SHA-256 dos arquivos originais do ensaio:

| Arquivo | SHA-256 |
| --- | --- |
| `plan.json` | `fd075962a785ecb169a6a9b0568f295d809f72e05215a672c293efaf5b00daf0` |
| `result.json` | `8becec29668cc13144086ae224e1f0c49751efc5c2917c54e7f9909dd889a0e9` |
| `wire.jsonl` | `3e322fbc04e8123a809b70c8e58af5e86a665a02d0d1a2f382932fd525f7c361` |

Esta prova cobre uma tarefa com líder controlada e dados sintéticos. Não mede
planejamento do líder por LLM, ganho de três workers, qualidade repetível,
aprendizado longitudinal ou isolamento da delegação convencional. A tentativa
antiga que devolveu o ID do registro e a tentativa posterior que formatou
`**51**` continuam registradas nos respectivos recibos; não foram reescritas.
