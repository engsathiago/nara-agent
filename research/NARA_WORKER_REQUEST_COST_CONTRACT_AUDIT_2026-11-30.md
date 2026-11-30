# Auditoria do teto contratado por requisição — 30/11/2026

Base auditada: `344ee9fc5f1e37c313dabb803c6a7195cd0a3cc6`.

O guard anterior recusava todos os workers quando `max_worker_cost_usd` estava
configurado. Agora uma rota concreta pode executar sob contrato explícito:
worker convencional, `SessionDB` local, provider `custom` e OpenAI Chat
Completions. Demais rotas continuam recusadas sob teto. A chave ausente/null
mantém o comportamento anterior sem orçamento.

Não houve descoberta de tarifas, inferência de gratuidade ou validação de
fatura externa. O limite depende da validade do contrato informado pelo
operador. Ele cobre a inferência principal contratada, não gastos arbitrários
de ferramentas nem a missão inteira. O gate financeiro geral permanece aberto.

## Implementação consumida

- `delegate_task` usa `build_budgeted_child`, fixa o identificador real do filho
  e abre o orçamento no `state.db` nativo. Nenhum store paralelo foi criado.
- `create_openai_client` instala transporte próprio sem retry interno ou proxy
  de ambiente e hook de admissão. Cliente/transport injetado é recusado.
- O hook valida URL e modelo do JSON efetivo antes de reservar atomicamente o
  teto integral. Cada retry do SDK passa novamente pelo mesmo hook.
- O recibo registra status HTTP; não há liberação do saldo por resposta,
  ausência de uso, erro ou timeout. Estimativas de custo permanecem separadas.
- Fallback e revisão em segundo plano são desativados; o caminho comum das
  inferências auxiliares recusa execução antes da rede sob esse orçamento.
- O resultado assíncrono contém o saldo reservado, quantidade de tentativas,
  identificador real da sessão e `external_invoice_verified: false`.

## Validação local

`scripts/run_tests.sh` executou nove arquivos, com **59 testes aprovados**:

```text
tests/tools/test_delegate_request_cost_contract.py
tests/agent/test_request_cost_budget.py
tests/tools/test_delegation_route_fields.py
tests/agent/test_provider_wire_seams.py
tests/agent/test_session_cost_status.py
tests/plugins/mission_control/test_specialist_dispatch_runtime.py
tests/agent/transports/test_chat_completions_reasoning_details_replay.py
tests/agent/test_create_openai_client_reuse.py
tests/agent/test_shared_http_transport.py
```

Depois foi adicionado o caso de resposta perdida/timeout e reexecutado
`tests/agent/test_request_cost_budget.py`: **6 testes aprovados**. São 60 casos
distintos aprovados no conjunto, sem usar bare pytest.

Evidências relevantes:

| Cenário | Resultado observado |
|---|---|
| 8 pedidos concorrentes, 2 handles SQLite, teto 0,02 e contrato 0,01 | Somente 2 POSTs atingiram o servidor; persistência conservou 0,02 após reabrir |
| SDK com 2 retries, HTTP 500 cobrado por tentativa | 2 POSTs; terceira tentativa negada antes do envio; sem fallback/rotação no erro de orçamento |
| Streaming real | Reserva anterior ao início do stream, resposta consumida normalmente |
| Resposta perdida após envio | Uma reserva sem status HTTP; novo envio negado com teto já consumido |
| Auxiliar sync, async e stream | Negados antes da rede |
| Mudança de URL/modelo | Negada; outro servidor recebeu zero pedidos |
| Redirecionamento HTTP 307 simulado | Somente origem enviada; destino sem contrato negado |
| Transporte opaco/store ausente | Recusados antes de qualquer pedido |
| Worker real com ferramenta de arquivo, teto 0,02 | `delegate_task` assíncrono concluiu após 2 inferências HTTP |
| Mesmo worker com teto 0,01 e fallback configurado | Primeira inferência executada, segunda negada; nenhuma rota alternativa usada |
| Identidade de orçamento | Session ID do recibo existe na árvore real do parent e aponta para o mesmo saldo SQLite |

O servidor HTTP dos testes usa uma cobrança fixa de um centavo por requisição
recebida conforme o contrato da fixture. A prova é contagem de pedidos e reservas
locais, não uma transação financeira real. O teste de redirecionamento usa
MockTransport; os demais testes de transporte descritos como HTTP usam loopback.

`scripts/nara-python scripts/check --base 344ee9fc5f1e37c313dabb803c6a7195cd0a3cc6`
passou os 16 checks, incluindo saúde do código sem itens bloqueadores/advisórios.

Configuração e limitações operacionais:
[`NARA_WORKER_REQUEST_COST_CONTRACTS.md`](../docs/NARA_WORKER_REQUEST_COST_CONTRACTS.md).
