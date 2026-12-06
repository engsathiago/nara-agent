# Contratos de custo de inferência por worker

`delegation.max_worker_cost_usd` limita **somente a inferência principal do worker
na rota contratada**. Não limita gastos arbitrários de ferramentas, serviços MCP,
processos executados, outros workers ou do agente principal. Não é um teto da
missão inteira nem uma verificação da fatura do fornecedor.

Sem um contrato suportado, um limite configurado continua impedindo a execução
do filho antes da primeira inferência. A chave ausente ou `null` preserva a
delegação normal. O suporte inicial é opt-in: worker convencional, `SessionDB`
local e cliente OpenAI Chat Completions com provider `custom`. Workers de memória
restrita, stores remotos, ausência de store, adapters nativos e transportes HTTP
customizados continuam sem suporte ao teto.

## Configuração

O operador só deve configurar um contrato se possuir um limite superior para
**cada requisição inteira**, válido para o endpoint e o modelo indicados. O teto
precisa cobrir qualquer tamanho de entrada/saída, raciocínio, modalidade,
`service_tier`, headers e credencial que a rota possa usar, inclusive rotação de
credenciais, erros cobrados e streaming interrompido. Uma estimativa de tokens ou
o nome de um modelo local não constitui esse contrato. Se o fornecedor não dá
esse limite, mantenha a rota sem contrato.

Exemplo ilustrativo para um gateway que realmente cobre no máximo US$0,01 por
requisição completa; esses números **não são uma tarifa de qualquer modelo**:

```yaml
delegation:
  provider: custom
  base_url: http://127.0.0.1:8000/v1
  model: modelo-contratado
  # Somente inferência principal; não cobre ferramentas ou a missão inteira.
  max_worker_cost_usd: 0.02
  worker_request_cost_contracts:
    - contract_id: gateway-contrato-v1
      provider: custom
      base_url: http://127.0.0.1:8000/v1
      model: modelo-contratado
      max_request_cost_usd: 0.01
```

Não configure contratos em `.env` nem inclua segredos neles. Credenciais seguem
a configuração normal do provider. O cadastro aceita apenas os campos acima;
identificadores e pares endpoint/modelo precisam ser únicos.

## Admissão e contabilização

1. O worker recebe seu identificador real de sessão antes da construção. Seu
   teto e contratos normalizados ficam congelados no mesmo `state.db` da sessão.
2. Antes de cada envio HTTP, o hook valida método POST, URL completa terminada em
   `/chat/completions` e o modelo do corpo JSON que efetivamente será enviado.
3. A transação SQLite reserva o teto integral e grava um recibo da tentativa.
   O teste e incremento são atômicos, inclusive entre handles independentes.
   Sem saldo, store disponível ou correspondência de contrato, não há envio.
4. Repetições do SDK e do loop precisam de nova reserva. Streaming também
   reserva antes de começar. Redirecionamentos passam novamente pela validação;
   outro destino/modelo não herda o contrato original.
5. A resposta registra somente seu status HTTP. Sucesso, erro, cancelamento,
   ausência de `usage` ou queda do processo **não devolvem** a reserva. Isso é
   conservador: uma tentativa pode consumir saldo mesmo sem chegar ao servidor.

Os valores são convertidos em microdólares: teto do worker arredondado para baixo,
teto da requisição para cima. Retomar o mesmo identificador conserva o saldo e
rejeita alterações no teto/contratos. Um novo worker recebe outro orçamento.
Os registros de reserva não são apagados ao excluir apenas a transcrição.

O transporte suportado é criado pelo próprio módulo: HTTPX HTTPTransport sem
retries internos, mounts ou proxies de ambiente. Clientes/transports injetados
são recusados, pois poderiam reenviar sem passar pelo hook. O retry suportado
ocorre acima do hook. Esse modo não usa o pool HTTP compartilhado dos workers
sem teto; a validação TLS configurada continua aplicada.

Fallback sem rota contratada é recusado nesse worker. Inferências auxiliares
Chat Completions com rota e teto declarados passam pela mesma reserva do owner;
outros protocolos e clientes sem transporte medido são recusados antes da rede.
Revisão em segundo plano também fica desativada.
Compactação ou outra função que dependa de inferência auxiliar poderá falhar;
não é prometida paridade funcional com um worker sem teto.

O recibo `request_cost_budget` informa `worker_session_id`, `limit_usd`,
`reserved_ceiling_usd`, `admitted_requests`, escopo `contracted_worker_requests`
e `external_invoice_verified: false`. Estimativas `cost_usd`/`cost_status`
continuam separadas; não são usadas para liberar saldo.

## Evidência e pendências

`tests/agent/test_request_cost_budget.py` exercita HTTP local real, concorrência
com dois handles SQLite, persistência, erros cobrados com retry do SDK, streaming,
auxiliares síncronos/assíncronos, alteração de rota/modelo e transporte opaco.
O redirecionamento usa transporte simulado para verificar que o segundo destino
não é enviado. `tests/tools/test_delegate_request_cost_contract.py` usa
`delegate_task`, worker AIAgent, ferramenta de leitura de arquivo e conclusão
assíncrona reais. Dois pedidos cabem em US$0,02; o segundo é bloqueado em US$0,01.

O gate geral de teto financeiro permanece aberto: faltam contratos verificáveis
dos fornecedores, reconciliação com fatura externa, adapters adicionais e um
orçamento que inclua todos os serviços/ferramentas da missão. Esta implementação
executa um contrato explicitamente fornecido; não prova que o fornecedor o cumpre.
