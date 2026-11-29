# Equipe e avaliador estruturado v3 — ensaio real sem promoção, 29/11/2026

O painel `structured-v3` foi pré-registrado antes da inferência em `research/NARA_TEAM_STRUCTURED_V3_PREREGISTRATION_2026-11-29.md`. Fonte do painel e avaliador: SHA-256 `ebd289a987f13c77f957e119a32f21292c7e3010b98104ef5657edcbaeedb48a`. O arquivo de pré-congelamento tem SHA-256 `e2afaa3b63895cd14200c441f2051f6009b803fba0067963a645daf06aced848` e inclui código, catálogo Legião, modelo e limite de 180 s por caso. A conferência posterior confirmou os mesmos hashes. Nenhuma regra ou tarefa mudou depois de ver as respostas.

Líder e dois workers usaram `qwen3.5:4b` local, digest `7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`. A bancada usou o catálogo Legião real e perfis `NARA_HOME` descartáveis. Os dois casos terminaram dentro do limite, com os workers verificados. O relatório bruto tem SHA-256 `99c1de27c8f6ce96d62bb433982d3fe5442a3c1e9a9a2d240d5476a4a87be2eb`; o recibo compacto arquivado em `research/evidence/NARA_TEAM_STRUCTURED_V3_RECEIPT_2026-11-29.json` tem SHA-256 `c0cc9dd5a179b47b05aa46d1bb9ed4872be65455727d6504916fbc9baa89a9e5`.

| Caso | Direto | Equipe | Tempo direto / equipe | Tokens direto / equipe |
| --- | ---: | ---: | ---: | ---: |
| Cotação com margem | 3/3 | 2/3 | 24,925 / 83,573 s | 2.469 / 8.471 |
| Reposição | 3/3 | 3/3 | 14,956 / 57,507 s | 1.978 / 4.750 |

A diferença na cotação é objetiva no avaliador congelado: a margem correta é cerca de 38,655%; a líder direta respondeu 38,65%, e a equipe, 38,7%, fora da tolerância de 0,02 ponto percentual. Lucro e cotação passaram em ambos. Na reposição, ambos acertaram cobertura, falta e ação estruturada. O recibo `research/evidence/NARA_TEAM_STRUCTURED_V3_2026-11-29.json` conserva as quatro saídas literais, checks, tempo, tokens, hashes e a limitação da bancada. O custo monetário do Ollama não foi observado, então não foi inferido a partir dos tokens.

**Decisão:** não promover a equipe. O braço direto somou 6/6 critérios, a equipe 5/6; a equipe demorou mais e consumiu mais tokens em ambos os casos. É uma execução pareada de apenas dois casos, com saída estruturada mais estreita que uma explicação conversacional. As notas antigas não foram reavaliadas com o novo avaliador. Os perfis e traços brutos permanecem em `/private/tmp/nara-team-v3-live-20261129` enquanto essa sessão existir.
