# Fatos da solicitação nos especialistas — 29/11/2026

A bancada `evals/dynamic_team_live` foi corrigida para entregar a cada filho a solicitação original do usuário em `context`, além da tarefa atribuída em `goal` e do prompt do especialista selecionado pela função de produção `_bind_task`. Antes da correção, o especialista de margem recebia a instrução de calcular, mas perdia os valores de compra e venda da solicitação. A regressão passou após a mudança: 3/3 testes focados.

Uma repetição real em perfil descartável com `qwen3.5:4b` (digest `7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`) foi registrada em `/private/tmp/nara-team-worker-facts-live/report.json`. Em `offer_margin`, a equipe excedeu o prazo de 300 s e o caso ficou sem comparação completa. Em `replenishment`, execução direta e equipe atingiram 2/3 critérios; direta: 51,206 s, 1.576 tokens; equipe: 107,356 s, 4.394 tokens. Os artefatos individuais têm SHA-256 `1acb3d1c10626f4123cd292272d7fedacca3d1fabd0510a7ae9d8513b9df5d9d` (direta) e `66ea26fc56ab3bd52c2b9fa0a64b9e6448041a19d76eb6a92f97c9aa8bf29e10` (equipe).

A correção garante que os filhos tenham os fatos necessários à missão neste harness. A medição não demonstrou ganho de qualidade ou tempo e não promove a Fase 5. O relatório e artefatos brutos permanecem locais e descartáveis; nenhum perfil normal foi alterado.
