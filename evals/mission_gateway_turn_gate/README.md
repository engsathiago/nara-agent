# Gate de retomada de missão por chat HTTP

Este gate usa uma missão criada pelo CLI em `NARA_HOME` temporário. O cliente faz
dois turnos em `POST /api/sessions/{id}/chat` do `APIServerAdapter` real. O
`AIAgent` e o fluxo de ferramentas reais processam uma chamada ao bridge
`tool_call` para `nara_mission_resume`. Depois o gate compara a missão, o goal
da sessão e o event log nas superfícies CLI e dashboard HTTP autenticado.

O teste reproduzível usa um modelo HTTP de loopback com resposta controlada.
Ele valida o encadeamento e a idempotência sem depender da escolha de um modelo.

```sh
scripts/nara-python -m evals.mission_gateway_turn_gate.run \
  --output /private/tmp/nara-gateway-turn-local
scripts/run_tests.sh tests/evals/mission_gateway_turn_gate/test_run.py \
  tests/plugins/mission_control/test_mission_surface.py -q
```

Para medir a escolha do modelo local instalado, use um diretório novo:

```sh
scripts/nara-python -m evals.mission_gateway_turn_gate.run \
  --output /private/tmp/nara-gateway-turn-qwen \
  --ollama-model qwen3.5:4b --natural-language
```

## Resultado observado em 29/11/2026

- Modelo controlado: `/private/tmp/nara-gateway-turn-gate-first-b/result.json`
  passou com dois turnos, quatro eventos de missão e um único `mission.goal_bound`.
- Qwen 4B com instrução explícita: `/private/tmp/nara-gateway-turn-gate-qwen-20261129-a/result.json`
  passou no mesmo fluxo.
- Qwen 4B com pedido natural, antes da correção:
  `/private/tmp/nara-gateway-turn-gate-qwen-natural-20261129-a/result.json`
  ficou `blocked`. O modelo buscou status de frota/memória, não retomou a missão
  e respondeu incorretamente que o provedor de memória ausente impedia a
  recuperação. O Mission Store ainda continha apenas `mission.created`.
- A descrição bilíngue e o hook `pre_llm_mission_context` no plugin apontam um
  pedido de continuidade com ID exato de missão existente ao instrumento de
  retomada. Repetido no perfil novo
  `/private/tmp/nara-gateway-turn-gate-qwen-natural-20261129-c/result.json`,
  o Qwen buscou `nara_mission_resume`, chamou a ferramenta nos dois turnos e
  obteve o mesmo `event_count=4` sem novo vínculo. O usuário não nomeou a
  ferramenta no pedido. O hook a nomeou no contexto da chamada LLM; portanto
  este ensaio prova o roteamento guiado pelo plugin, não seleção sem auxílio.

Este gate não atravessa Telegram/WhatsApp/Discord nem ações do Electron. O
modelo controlado e um ensaio de Qwen não provam confiabilidade geral em
pedidos variados. Para aceitar a continuidade entre todas as superfícies,
faltam ensaios com adaptador de mensagem real e cliente Desktop.
