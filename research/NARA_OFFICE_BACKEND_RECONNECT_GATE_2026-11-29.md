# Nara Office após queda do backend local

## Topologia realmente executada

Na versão atual, o Electron local chama `nara gateway ensure --json` e se conecta ao gateway que atende também `/api/plugins/mission-control/*`. Ele não inicia um processo `nara serve` separado nessa topologia. O teste derruba o processo gateway que efetivamente atende a janela, identificado pelo `gateway.lock` de um `NARA_HOME` temporário e conferido no censo de processos desse sandbox. A janela Electron permanece aberta.

## Prova de ponta a ponta

`apps/desktop/e2e/nara-office-reconnect.spec.ts` cria e planeja a missão pela CLI, abre a Nara Office pela barra lateral do Electron e clica **Resume**. A API HTTP do mesmo gateway cria uma sessão e o modelo de loopback emite `tool_call` para `nara_mission_resume`. Antes da queda, a CLI confirma uma missão `running`, um `mission.goal_bound` para `office-reconnect-chat` e o goal real persistido em SessionDB.

O teste envia `SIGKILL` somente ao PID validado do sandbox. Depois, a CLI grava a transição legítima para `waiting`. O Electron permanece com o mesmo PID e a mesma página. Seu supervisor reinicia o gateway com outro PID; a barra de estado volta a **Backend ready** e a Nara Office mostra `waiting` em exatamente um cartão, com **Resume** disponível e sem erro de consulta. Essa mudança visível exigiu um novo GET da autoridade após a queda: o cache anterior mostrava `running`.

Após a reconexão, `GET /api/sessions/office-reconnect-chat` responde pelo mesmo ID; `load_goal` mantém o objetivo, `goal_ref.session_id` mantém a sessão e o Event Log contém os quatro eventos originais mais somente a transição esperada para `waiting`. `nara mission list` retorna uma só missão. A limpeza encerra somente os processos e arquivos do sandbox.

## Resultado e limites

- `scripts/run-in-nara-env pnpm --dir apps/desktop typecheck`: passou.
- `scripts/run-in-nara-env pnpm --dir apps/desktop build`: passou.
- `scripts/run-in-nara-env pnpm --dir apps/desktop exec playwright test e2e/nara-office-reconnect.spec.ts --reporter=list --workers=1`: passou no macOS local com janela real, gateway real e modelo de loopback.

O teste passou em 33,4 s na execução final; outra execução funcional levou cerca de 1,8 min durante a preparação fria do app e a carga concorrente da máquina. Não houve timeout do backend. O erro de uma tentativa intermediária foi no seletor do próprio teste (`getByText` para uma label fragmentada); o snapshot acessível já mostrava `button "Backend ready"` e a missão `waiting`, e a execução final usa o seletor por papel/nome.

O gate prova recuperação depois de uma queda entre turnos já concluídos. Não prova replay de um turno interrompido, preservação de frames WebSocket em voo, mensageiro externo, modelo que decide a ferramenta sem instrução, nem reconciliação de efeito externo desconhecido. O teste não iniciou nem matou `nara serve`, porque esse processo não é o backend local desta versão do Electron.
