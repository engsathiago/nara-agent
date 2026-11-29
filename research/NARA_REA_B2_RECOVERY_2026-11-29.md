# REA B2: recuperação de captura após queda — 29/11/2026

O gate em `evals/rea_recovery_gate/` executou o REA 6.7.0 sobre a fixture
binária própria. Antes de cada captura, a Nara gravou a missão e a intenção
`pending` no Event Log/Receipt Store. O worker sofreu duas quedas controladas
após a captura:

- Com Evidence preservada: uma nova instância reabriu os stores, validou hash,
  saída e comparação pela própria REA, anexou o artefato, confirmou o recibo e
  concluiu a missão. Houve uma captura e nove eventos; a segunda retomada não
  acrescentou eventos.
- Sem Evidence preservada: a nova instância marcou o recibo `unknown` e a
  missão `needs_input`, retornando `reconcile_required`. Houve uma captura e
  seis eventos; a segunda retomada não repetiu a captura nem mudou os eventos.

O SHA-256 do binário permaneceu igual antes e depois. O resultado público
sem dados de perfil está em
`research/evidence/NARA_REA_B2_RECOVERY_2026-11-29.json`; o resultado bruto
local fica em `/private/tmp/nara-rea-recovery-live-20261129/result.json`.
Os testes focados passaram (2/2), assim como `scripts/check --only health,ruff`.

O REA oferece captura e comparação de Evidence, mas esta versão não expõe
continuação de uma captura interrompida. Sem Evidence validável, o sistema
preserva a incerteza e não anuncia sucesso. O gate cobre apenas a fixture local;
Android, firmware, execução remota e reconciliação de efeitos externos de
outros destinos continuam sem prova B2.
