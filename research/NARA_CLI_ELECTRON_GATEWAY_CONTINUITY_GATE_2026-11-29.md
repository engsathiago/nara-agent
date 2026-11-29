# Gate integrado de missão: CLI → Electron → chat HTTP

## Contrato exercitado

O teste `apps/desktop/e2e/nara-office-mission.spec.ts` usa um único `NARA_HOME` temporário. A CLI cria `native-office-proof` e a leva a `planned`. Uma janela real do Electron abre **Nara Office** pela barra lateral, lê essa missão pelo `ctx.rest` do plugin e clica **Resume**. A CLI confirma `running` com os três eventos esperados. O botão altera o estado da missão; ele não inventa nem vincula uma sessão de conversa.

O teste inicia o gateway HTTP real sobre o mesmo perfil. `POST /api/sessions` cria `api-office-proof` e `POST /api/sessions/api-office-proof/chat` envia uma instrução de continuação. O servidor de modelo local, controlado pelo teste, emite uma chamada `tool_call` para a ferramenta deferida `nara_mission_resume`. O runtime despacha a ferramenta do plugin; a resposta do chat contém `mission_id` e `session_id`. A CLI lê `goal_ref.session_id=api-office-proof`, o goal real de `nara_cli.goals.load_goal` contém o objetivo original e o Event Log acrescenta exatamente um `mission.goal_bound`. Há uma só missão na lista.

O teste encerra o processo gateway, inicia outro sobre o mesmo perfil e envia uma segunda mensagem para o mesmo endpoint de sessão. A resposta preserva `session_id=api-office-proof`, o goal continua legível, o Event Log permanece com quatro eventos e a transcrição HTTP da sessão contém o resultado da chamada de ferramenta. O Electron anexa ou inicia o daemon local via `nara gateway ensure`; o teste também inicia um processo HTTP separado sobre o mesmo perfil. Todos leem a mesma autoridade persistida. A parada/reinício controlada foi apenas do processo HTTP do teste, depois do primeiro turno concluído; não prova recuperação do daemon ao qual a janela está anexada.

## Comandos e resultado

- `scripts/run-in-nara-env pnpm --dir apps/desktop typecheck`: passou.
- `scripts/run-in-nara-env pnpm --dir apps/desktop build`: passou.
- `scripts/run-in-nara-env pnpm --dir apps/desktop exec playwright test e2e/nara-office-mission.spec.ts --reporter=list --workers=1`: **1 teste passou** no macOS local; janela, API e modelo foram loopback e os dados ficaram no perfil temporário.

## Limites

O modelo de teste recebe uma instrução explícita `E2E_CALL(tool_call)`; o gate prova o caminho da ferramenta e a identidade persistida, não que um LLM arbitrário escolheria essa ferramenta sem orientação. Um teste separado com `qwen3.5:4b` e dois turnos HTTP reais está em `research/NARA_GATEWAY_TURN_CONTINUITY_2026-11-29.md`, sem a etapa Electron na mesma execução. O teste não cobriu mensageiros externos, reconexão WebSocket da janela, queda durante um turno, conclusão/verificação da missão, nem efeitos externos.
