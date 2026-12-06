# Fallback de provedor dentro de uma missão — resultado de 06/12/2026

## Código e prova roteirizada

O runtime já fazia fallback em `agent/chat_completion_helpers.py`. O ajuste
adiciona o hook `model_fallback_activated` e um evento persistente
`llm.route.changed` no ExperienceLedger do Mission Control. O evento liga a
troca à sessão, task, turno e request que falhou, e grava somente modelos,
providers e motivo tipado. Não contém credencial, URL, corpo do prompt ou
mensagem bruta de erro. A mesma entrega do evento não duplica o recibo.

Quatro testes focados passaram em `scripts/run_tests.sh`. Dois percorrem HTTP
real com primário 401 e secundário roteirizado, inclusive o identificador
`gpt-oss:120b-cloud`, usando `streaming: false`. Ambos escrevem e leem o
arquivo, confirmam recibos, verificam o artefato CAS e fecham a missão. Outro
teste executa o próprio harness opt-in por proxy medidor e transporte HTTP
roteirizado, incluindo limite e resultado final. O teste do ledger reabre o
armazenamento e reentrega a mesma troca sem duplicação.

## Ensaios opt-in com Ollama Cloud

O plano e os tetos foram registrados em
`research/NARA_PROVIDER_FAILOVER_CLOUD_PREREGISTRATION_2026-12-06.md` antes de
qualquer inferência. O primeiro recibo está em
`research/evidence/NARA_PROVIDER_FAILOVER_CLOUD_FIRST_NEGATIVE_2026-12-06.json`:
houve 401 e o evento de fallback, mas o medidor recusou as chamadas
secundárias antes de encaminhá-las. O preflight identificou que o harness
resetava o modo sem streaming no fallback; ele passou a fixar
`model.streaming: false` no perfil descartável.

Na única repetição corrigida, o primário falhou uma vez com HTTP 401 e o
secundário `gpt-oss:120b-cloud` respondeu cinco vezes. Foram reportados
17.223 tokens de entrada e 732 de saída; não houve negação do medidor nem
excesso de orçamento. O modelo tentou usar `write_file`, mas o backend da
ferramenta respondeu `Permission denied` para o perfil temporário criado no
TMPDIR do macOS (`/var/folders/.../T`). Não houve arquivo, leitura, artefato
nem missão concluída. O recibo integral e negativo está em
`research/evidence/NARA_PROVIDER_FAILOVER_CLOUD_SECOND_NEGATIVE_2026-12-06.json`.

O harness passou a criar o perfil de ensaio em um diretório temporário curto
resolvido pelo próprio harness quando disponível. O
teste roteirizado exercita esse caminho e passa.

## Reteste Cloud com workspace corrigido

O [novo pré-registro](NARA_PROVIDER_FAILOVER_CLOUD_RETEST_PREREGISTRATION_2026-12-06.md)
foi gravado no commit `96a8e7d30b` antes de uma execução adicional. O
[recibo](evidence/NARA_PROVIDER_FAILOVER_CLOUD_RETEST_2026-12-06.json)
(SHA-256 `08bae530c8ac54c914606e23e2ee352756f05355373d02ddd4748969e5a17b04`)
registra `passed` em todos os dez critérios. Houve um POST ao primário e um
evento `llm.route.changed` com motivo `auth`. O secundário
`gpt-oss:120b-cloud` respondeu três vezes, com 9.377 tokens de entrada e 201
de saída reportados, nenhuma chamada negada pelo proxy e nenhum excesso dos
limites pré-registrados. `write_file` e `read_file` tiveram recibos confirmados;
os bytes do arquivo e o artefato CAS compartilharam o SHA-256
`2da79e4b63c9f14ea8ae650186ccdd4aeb70bffddcc183d41f98bb06d21ef9e5`.
O verificador retornou `pass`, a missão terminou `completed` e sua projeção
permaneceu consistente.

Esse reteste fecha a prova de **uma missão simples com fallback Cloud real**.
Não mede custo monetário, seleção geral do melhor modelo, restart nem
qualidade estatística; esses gates continuam abertos.
