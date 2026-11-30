# Encerramento de plano inválido antes do input

O follow-up do harness v3 liquida uma missão bloqueada antes do primeiro
`computer_use` de input: Receipts `failed` com `dispatched:false/effect:none`
quando os dois markers estão ausentes, verificação dessa ausência `pass`,
Verification do critério da missão `fail` com artefato, e Mission `failed`.
Se algum marker já existir, os Receipts ficam `unknown/inconclusive` em vez de
afirmar ausência de efeito. Falhas depois de iniciar input não passam por esse
caminho.

A regressão canônica passou 3/3. Uma execução determinística com duas fixtures
próprias e planner inválido, sem LLM e sem input, confirmou Mission `failed`,
ambos Receipts `failed/pass` com ausência de efeito, Verification `fail`,
ambos markers ausentes e cleanup das janelas. Hashes da execução:

- `result.json`: `5b3d962ca2cda89b59b56b0eb3b0f02b102442586765ce81e18692823e02c4b6`
- `pre-dispatch-failure.json`: `705536f820e66a52df79c5840cc6be7b0b30dc89d742231558b6c80154f63f62`
- `missions.db`: `ea28f0d5cb37760e1bccd506401d35ee47f2327b65f48eb96e642ca4e6dabc32`

O recibo histórico da inferência única v3 permanece sem edição, SHA256
`cfcf9889f1284fb63d06f39e4870b60e2bcb54981644cca657ffe75a4467ecb7`.
O resultado desse ensaio continua negativo; não houve nova inferência.
