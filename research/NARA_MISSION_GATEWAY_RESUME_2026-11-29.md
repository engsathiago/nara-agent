# Retomada de missão pelo registro público de ferramentas

## Incremento implementado

O plugin Mission Control registra `nara_mission_resume` por `ctx.register_tool`. A ferramenta recebe `mission_id` do modelo e `session_id` exclusivamente do contexto do runtime. Ela vincula a missão a essa sessão, persiste o goal existente, e leva uma missão `draft` a `running` (ou retoma `planned`/`waiting`). Chamadas repetidas da mesma sessão não acrescentam eventos. Outra sessão recebe `refused`.

O vínculo exclusivo foi implementado em `MissionStore.bind_goal` no mesmo `BEGIN IMMEDIATE` que lê as projeções e grava `mission.goal_bound`. A guarda cobre as duas direções: uma missão não pode pertencer a duas sessões e uma sessão não pode ter duas missões não terminais. Quando a missão anterior termina, a sessão pode vincular outra. `save_goal` ocorre depois da reivindicação. Se o goal não for legível depois da escrita, a ferramenta retorna `goal_unavailable` e não avança o status; o claim permanece registrado para uma tentativa da mesma sessão. Missões terminais e `needs_input` não são retomadas pela ferramenta.

## Prova executada no host local

- `scripts/run_tests.sh tests/plugins/mission_control/test_mission_surface.py tests/plugins/mission_control/test_plugin.py tests/plugins/mission_control/test_goal_bridge.py -q`: 9 testes passaram em 3 arquivos na versão final.
- `test_goal_claim_has_one_winner_across_concurrent_sessions`: 8 bases SQLite isoladas, cada uma com duas threads iniciadas juntas por barreira, sessões distintas e exatamente um evento `mission.goal_bound`; projeção reconstruída coincide com a armazenada.
- `test_session_claim_has_one_active_mission_across_concurrent_missions`: teste red reproduziu dois vínculos na mesma sessão (`len(winners) == 2`); a guarda transacional passou 8 corridas com um único vencedor e permitiu nova missão após cancelar a anterior.
- `test_runtime_registry_resume_binds_only_calling_session`: descoberta real de plugins, schema presente no catálogo não colapsado que alimenta Tool Search, `registry.dispatch` real, goal persistido na SessionDB do perfil temporário, `session_id` falso nos argumentos ignorado, outra sessão e uma segunda missão na mesma sessão recusadas, repetição sem evento extra.
- `uvx ruff@0.15.22 check` nos arquivos deste incremento: passou. `scripts/check --only health,ruff` passou em health e falhou em Ruff por `FURB167` em `evals/computer_use_ax_gate/run_gate.py:77`, arquivo de outro gate simultâneo, fora desta alteração.

## Escopo e limite

Este gate comprova a superfície pública que um turno de agente do gateway pode chamar. O catálogo padrão pode expor a ferramenta via `tool_search`/`tool_call`, não como função direta, conforme o tamanho do toolset. O teste não passou por um adaptador de WhatsApp/Telegram/Discord, uma resposta gerada por LLM, nem demonstrou uma conversa que escolha espontaneamente essa ferramenta. A Nara Office continua mostrando Mission Control somente via GET; o Desktop ainda não fornece cancelar/retomar pela UI. Assim, o contrato completo CLI → Desktop → gateway em `NARA_BUILD_CONTRACT.md` permanece parcialmente aberto.

Próximo gate mínimo: um adaptador local de teste deve criar um turno com `session_id` estável, descobrir/chamar `nara_mission_resume` pelo fluxo `tool_call`, e comparar `mission_id`, goal e event log com o CLI e o dashboard autenticado no mesmo perfil. Depois, a UI Desktop precisa de ações reais contra o mesmo store, com controle de versão/autoridade e prova de atualização ao vivo.
