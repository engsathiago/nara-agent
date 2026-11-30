# Custo por worker: auditoria vertical (2026-11-29)

## Caminho real

`delegate_task` cria um `AIAgent` filho. Cada resposta passa por
`agent.turn_usage.record_response_usage` (ou pelo caminho Codex em
`agent.codex_runtime`) e estima custo com `agent.usage_pricing.estimate_usage_cost`.
O filho fornece `session_estimated_cost_usd` e `session_cost_status` ao resultado
de delegação; `tools.delegate_tool_results` soma o custo conhecido ao principal.
O `worker_profile` v1 configura apenas ferramentas e `max_iterations`.

## Recibo de execução

Fixture local com `FakeLLMServer` e child real: resposta concluída, 100 tokens de
entrada, 20 de saída, `cost_usd=0.0`, `cost_status=unknown` para modelo sem tarifa
conhecida. Zero no campo numérico representa **parcela conhecida zero**, não custo
gratuito. Nenhum serviço externo ou aplicativo pessoal participou do teste.

O teste `tests/agent/test_session_cost_status.py` percorre a contabilidade real de
três respostas: precificada → sem preço → precificada. O estado de sessão observado
é `estimated → unknown → unknown`; o valor numérico continua a somar somente as
parcelas estimáveis. Um segundo teste cobre resposta sem `usage`. O teste de
delegação verifica que custo desconhecido de um filho não vira `estimated` no
principal. Resultado focado: 7 testes passaram.

## Correção e limite

A correção preserva `unknown` após uma chamada realmente sem preço ou sem `usage`,
inclusive no caminho Codex e na soma dos filhos. O estado inicial `unknown`, antes
de qualquer resposta, não é tratado como preço ausente. Os recibos por chamada
continuam com seus estados originais; o sinal acumulado é reiniciado em nova sessão.

Ainda **não há teto rígido em USD por worker**. Algumas rotas não têm tarifa
verificável, e o consumo só é conhecido após a resposta. O primeiro pedido já pode
ultrapassar um teto hipotético. A infraestrutura atual não possui reserva de custo
antes da chamada nem limite superior garantido por resposta. `max_iterations`
limita iterações, não dólares. Nenhum valor de custo desconhecido foi inventado.
