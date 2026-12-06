# Limite de custo por requisição para workers de missão

Uma missão com `budget_usd` só admite um cartão Kanban quando a rota principal
tem um contrato explícito de **custo máximo por requisição inteira**. A Nara
reserva esse máximo antes de cada POST ao modelo. A reserva pertence à missão
e ao worker; os dois contadores são atualizados na mesma transação do gateway.
Workers concorrentes, retries do SDK e novas tentativas após queda disputam o
mesmo teto. Uma resposta perdida mantém a reserva inteira consumida.

Configuração inicial no perfil do assignee:

```yaml
model:
  provider: custom
  default: meu-modelo
  base_url: https://provedor.example/v1

mission_control:
  max_worker_cost_usd: 0.50
  request_cost_contracts:
    - contract_id: meu-modelo-preco-fixo
      provider: custom
      base_url: https://provedor.example/v1
      model: meu-modelo
      max_request_cost_usd: 0.10
    - contract_id: meu-julgador-preco-fixo
      provider: custom
      base_url: https://provedor.example/v1
      model: meu-julgador
      max_request_cost_usd: 0.10

auxiliary:
  goal_judge:
    provider: custom
    model: meu-julgador
    base_url: https://provedor.example/v1
```

`budget_usd` é definido na missão. Se `max_worker_cost_usd` for omitido, o
worker herda o teto da missão. O endpoint e o nome do modelo devem corresponder
exatamente ao contrato. Para `goal_mode`, declare também um contrato separado
em `mission_control.request_cost_contracts` com `model: meu-julgador`, endpoint
idêntico ao de `auxiliary.goal_judge` e um `contract_id` distinto. A requisição
do julgador consome o mesmo teto da missão e do worker. Rotas com custo
desconhecido, preço apenas por token, protocolo diferente de Chat Completions,
julgador `auto`, fallback sem contrato ou contrato ausente continuam com
`budget_unavailable`. A Nara não
substitui esse limite por uma estimativa pós-resposta.

O comando `nara_mission_start` também aceita `budget_usd` explícito no chat e
persiste esse limite na missão antes de admitir cartões. Repetir a chamada com
outro limite é recusado. As chamadas da líder antes da criação ainda não são
reservadas no ledger; o teto continua limitado aos workers admitidos.
O pedido direto `Crie uma missão para OBJETIVO. O critério é que CRITÉRIO.
Orçamento máximo: US$ 0,02.` é admitido antes da primeira inferência quando a
entrada tem um identificador durável. O valor literal é preservado na missão;
um replay que tente alterar o teto é recusado. Essa admissão antecipada não
reserva as chamadas da líder: o teto monetário total ainda não está garantido.
O Nara Office mostra o teto declarado com esse escopo nas interfaces Web e
Desktop. O valor exibido não é uma soma de gastos nem uma fatura verificada.

No processo de um worker com orçamento, a inferência auxiliar Chat Completions
com rota explicitamente contratada passa pela mesma reserva atômica do owner.
Qualquer rota sem contrato é recusada antes do envio, inclusive em threads sem
o contexto da conversa. O título do cartão Kanban vem do próprio cartão e
dispensa modelo.
Subagentes na mesma rota contratada precisam passar pela reserva do owner;
rotas secundárias sem contrato falham fechadas.

Esse bloqueio cobre os clientes de inferência internos da Nara. Ferramentas
capazes de executar comandos ou HTTP arbitrário podem acessar serviços pagos
por fora desses clientes; suas cobranças não entram neste ledger. Portanto,
`budget_usd` ainda não é um teto financeiro total para a missão.

O valor `max_request_cost_usd` é uma declaração do operador sobre a cobrança
máxima da rota; a Nara não verifica a fatura externa. Cada reserva permanece
no valor máximo mesmo quando o servidor informa menor uso. O HTTP 200/erro
é registrado, mas não libera saldo: uma queda entre envio e resposta pode ter
sido cobrada. O Experience Ledger registra uso observado separadamente. Assim,
esta é uma proteção conservadora para rotas com preço máximo conhecido, não
uma liquidação de fatura nem suporte geral a todos os provedores pagos.

O ensaio vertical com `NARA_HOME` temporário executa dois workers Kanban
concorrentes contra um servidor HTTP local e comprova que duas requisições de
US$ 0,01 esgotam uma missão de US$ 0,02 sem uma terceira admissão. Outro
ensaio mata o worker após o primeiro POST, reabre o banco, inicia o sucessor
e confirma que a reserva ambígua de US$ 0,01 impede reenvio. A suite focada
está em `tests/plugins/mission_control/test_mission_request_budget.py`.

Ainda faltam reserva da líder antes de criar a missão, contabilização de
modelos com preço por token e faturamento real, e contratos para outros
protocolos auxiliares.
Por isso o Gate 3 global continua aberto.
