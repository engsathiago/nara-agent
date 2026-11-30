# TAR v1: triagem interrompida por contador incorreto

Protocolo congelado no commit
`4d18327f6eea642afc77fb4fd06d4312cd084f24` antes da primeira
inferência. A única chamada feita foi para o caso de desenvolvimento de
symlinks. O agente reportou `ollama-cloud/glm-5.3`, e o log da Nara registrou
`api_calls=1/1`, `max_iterations_reached(1/1)` e 1132 caracteres de resposta.
O contador de sessão consultado pelo harness (`agent.session_api_calls`)
retornou 0. Pela regra congelada, o harness marcou violação do contrato de
contagem e parou. Os casos PAX, diretórios e bytes não receberam chamadas.

O script retornado **não foi avaliado** porque o protocolo mandava parar
quando o contador diferisse de 1. Portanto não há nota, falha TAR
reproduzível, baseline end-to-end nem evidência de aprendizado. O objeto de
retorno de `run_conversation` tem um campo por turno `api_calls`, que será
preferível em uma calibração futura; a troca de contador não será usada para
regraduar esta tentativa. Não há digest de pesos imutáveis nem custo em USD
verificável.

Uma varredura de 17 arquivos do perfil descartável mais stdout/stderr
encontrou zero ocorrências da chave. Os recibos estão em
`research/evidence/NARA_TAR_BASELINE_CALIBRATION_V1_2026-11-29.json`.
Qualquer novo ensaio requer protocolo/commit próprios, casos inéditos,
contador corrigido e uma única chamada por caso. Mesmo uma falha nessa
triagem ainda precisará ser confirmada com Nara+terminal e orçamento
end-to-end idêntico antes de reservar holdout ou canário.
