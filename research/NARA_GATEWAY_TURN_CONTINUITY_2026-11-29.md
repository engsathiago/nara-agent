# Continuidade de missão pelo chat HTTP local — 29/11/2026

## O que foi executado

Um perfil temporário recebeu uma missão criada pelo CLI, a sessão
`gateway-turn-session` e dois turnos HTTP no endpoint real
`/api/sessions/{id}/chat`. O `AIAgent` processou a seleção de ferramentas;
`nara_mission_resume` vinculou a missão à sessão do runtime. A leitura final
do CLI e a API autenticada do dashboard viram o mesmo log de quatro eventos;
o segundo turno não criou outro `mission.goal_bound`.

O gate controlado usa um servidor local de respostas OpenAI compatíveis para
fixar a escolha da ferramenta. Ele passou em
`/private/tmp/nara-gateway-turn-gate-first-b/result.json`. Um turno com
`qwen3.5:4b` e instrução explícita de usar a ferramenta passou em
`/private/tmp/nara-gateway-turn-gate-qwen-20261129-a/result.json`.

## Falha observada e correção

O primeiro pedido natural, “Continue a missão gateway-turn-mission que eu criei
antes nesta conversa. Depois diga em uma frase onde ela está”, falhou no
`qwen3.5:4b`. O modelo buscou status genéricos de missão/frota e memória,
não chamou a retomada e respondeu que a memória ausente impedia recuperar a
missão. Isso era falso: o Mission Store mantinha a missão `draft` com somente
`mission.created`. Recibo:
`/private/tmp/nara-gateway-turn-gate-qwen-natural-20261129-a/result.json`.

A superfície do plugin agora descreve a ferramenta em inglês e português e
um hook `pre_llm_call` identifica **somente** um pedido de continuidade com ID
exato de missão existente, não terminal e acessível à sessão. Ele acrescenta
ao contexto do turno a origem durável Mission Control e a ferramenta adequada.
Pedidos sem esse ID, missões terminais e missões vinculadas a outra sessão não
recebem a sugestão. O hook não altera a missão.

O mesmo pedido natural em perfil novo passou duas vezes com `qwen3.5:4b`:
`/private/tmp/nara-gateway-turn-gate-qwen-natural-20261129-c/result.json`.
O primeiro turno buscou `nara_mission_resume`, chamou a ferramenta e recebeu
`status=running, event_count=4`; o segundo a chamou e recebeu os mesmos quatro
eventos. O usuário não nomeou a ferramenta; o hook do plugin a sugeriu ao
modelo. Isso demonstra roteamento guiado pelo plugin, não seleção sem auxílio
nem taxa de acerto geral do modelo.

## Validação e limites

- `scripts/run_tests.sh tests/evals/mission_gateway_turn_gate/test_run.py tests/plugins/mission_control/test_mission_surface.py -q`: 7 testes passaram.
- `scripts/nara-python scripts/check`: 16 checks passaram.
- Os perfis e a inferência local não tocaram o perfil de usuário da Nara.
- O gate não usou um adaptador de mensageria externo nem o cliente Electron.
  A aceitação CLI → Desktop → gateway permanece parcial.
