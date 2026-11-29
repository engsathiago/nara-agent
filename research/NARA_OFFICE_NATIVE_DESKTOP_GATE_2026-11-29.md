# Nara Office no Electron nativo

O plugin bundled `apps/desktop/src/plugins/nara-office/` registra a rota `/nara-office`, item da barra lateral e entrada na palette pelo registro de contribuições do Desktop. Seu ID é `mission-control`, portanto `ctx.rest` usa a namespace `/api/plugins/mission-control/*` já implementada no backend. O plugin não abre outro banco e não mantém projeção própria: lê `GET /state`, chama `POST /missions/{id}/actions` com `expected_version` e `request_id`, e invalida a consulta após qualquer resposta.

A chave da consulta inclui conexão e perfil do gateway ativo. Trocar de perfil remonta a interação local e aciona nova leitura; uma resposta antiga permanece na chave da origem. O estado visível vem da projeção canônica e atualiza a cada três segundos. Erro 409 aparece ao usuário e força nova leitura. O botão Retomar só aparece para `planned`/`waiting`; Cancelar para os estados admitidos pelo contrato. A confirmação e o cartão avisam quando há efeitos externos pendentes/desconhecidos, que não são desfeitos pelo cancelamento.

## Prova

- `pnpm --dir apps/desktop typecheck`: passou.
- `pnpm --dir apps/desktop exec eslint src/plugins/nara-office`: passou.
- `pnpm --dir apps/desktop exec vitest run src/plugins/nara-office`: 3 testes passaram. O teste de ação renderizou a página, leu uma missão planejada pelo REST injetado, clicou Retomar, verificou o POST com versão 2, recebeu versão 3 e releu o estado. Outro teste recebeu 409, buscou a projeção nova e trocou de perfil sem reutilizar o cache anterior. O terceiro usou o registro real de contribuições para conferir rota e navegação nativas.
- `pnpm --dir apps/desktop exec playwright test e2e/nara-office-mission.spec.ts --reporter=list --workers=1`: teste Electron com backend e perfil isolados passou. A CLI criou e planejou a missão, a janela entrou na Nara Office pela navegação lateral, exibiu a missão e clicou Retomar. Uma nova leitura pela CLI confirmou `running` no mesmo MissionStore e exatamente três eventos: criação, planejamento e retomada.
- O backend da mesma API já tem prova autenticada e persistida em `research/NARA_OFFICE_ACTION_GATE_2026-11-29.md`.

## Limite

O teste Electron desta etapa comprova navegação, leitura e ação pelo gateway local até a autoridade persistida. O gate posterior em `research/NARA_CLI_ELECTRON_GATEWAY_CONTINUITY_GATE_2026-11-29.md` passou pelo chat HTTP de teste, e `research/NARA_OFFICE_BACKEND_RECONNECT_GATE_2026-11-29.md` provou a recuperação da página após matar o daemon local com a janela aberta. Ainda não há prova de continuidade de um turno interrompido, frames WebSocket durante a queda ou cancelamento de um worker já em execução. A consulta de três segundos é o mecanismo atual de atualização da página; um worker já em execução pode continuar até o próximo checkpoint após cancelamento.
