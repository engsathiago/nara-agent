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
teste roteirizado exercita esse caminho e passa. **Não houve terceira chamada
Cloud**: a correção do caminho não está validada com o modelo remoto. Portanto,
o gate de missão completa sob fallback Cloud continua aberto, embora o
fallback de transporte, a atribuição da rota e a prova vertical roteirizada
estejam validados. O teste cobre uma rota e um arquivo simples; não demonstra
ranking geral de modelos, restart nem qualidade estatística.
