# Reteste registrado: fallback Cloud com workspace corrigido

O ensaio anterior de fallback Cloud terminou sem arquivo porque `write_file`
recebeu `Permission denied` no diretório temporário do macOS. O harness atual
<!-- no-tmp: ok — descrição do diretório usado no reteste reproduzível -->
usa um workspace descartável sob `/tmp` quando disponível. Esta mudança já
passou no teste vertical roteirizado; falta a execução com o modelo Cloud.

Executar **uma vez** `evals/provider_failover_mission/run.py` no commit do
harness `76efd14236`, usando `gpt-oss:120b-cloud` pelo Ollama 0.40.5 local.
Primário HTTP 401, secundário por proxy loopback e missão previamente criada.
O perfil, a missão e `delivery.txt` ficam no diretório descartável; a
credencial permanece no serviço Ollama e não entra no relatório.

Critérios sem alteração do ensaio original: um POST ao primário; evento
`llm.route.changed` com motivo `auth`; somente respostas secundárias; turno
concluído; bytes exatos `Nara provider fallback completed.\n`; um recibo de
escrita e leitura confirmados; artefato CAS verificado; missão `completed` e
projeção íntegra. Limites: até 5 chamadas Cloud, 320 tokens de saída por
chamada, 70 segundos, até 60.000 tokens de entrada reportados, sem nova
admissão após 50.000. O script retorna resultado negativo se qualquer
critério falhar. Não haverá rerun automático, ajuste de prompt ou ampliação
de limite após ver a resposta.

Este reteste valida somente esse arquivo e essa rota; não prova escolha geral
de modelos, retomada após queda nem custo monetário total.
