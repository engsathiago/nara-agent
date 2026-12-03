# Build macOS bundled — 2c3cf5a

Em 2026-12-02, `scripts/build-bundle.sh --variant bundled` terminou com exit 0 a
partir da árvore limpa `2c3cf5af7b95f01d90985742054252ae9f037590`. O stamp em
`apps/desktop/build/install-stamp.json` registra `dirty=false`,
`source=commit-build`, `payload=bundled` e esse commit. A árvore `main`
permaneceu limpa depois do build.

| Artefato em `apps/desktop/release/` | SHA-256 |
| --- | --- |
| `NaraBundled-0.0.0-mac-arm64.dmg` | `d411b331142bb6267f00e97b83f1033fff93b142f8586607fb3dedb698aa3564` |
| `NaraBundled-0.0.0-mac-arm64.zip` | `4ec3bdc59e9aa245517083d3ff44aa3062856fc5b2d393d335ff4da74879c803` |

`hdiutil verify` aprovou o DMG. `zipinfo -t` leu 130.767 arquivos,
3.904.015.337 bytes descompactados e 1.339.960.452 bytes comprimidos. O
launcher `agent-payload/bin/nara-2c3cf5a --version`, com `HOME` e `NARA_HOME`
temporários, retornou exit 0 e `Nara Agent v0.0.0 · commit-build ·
2c3cf5af7b95`, Python 3.14.9. Esse smoke comprova a inicialização do CLI
empacotado, não uma missão completa dentro do app.

O pacote anterior, do commit `ce791cd`, permanece em
`/Users/fate/Desktop/Nara-release-pre-2c3cf5a/` como DMG e ZIP. Seus hashes
coincidem com o recibo
`research/NARA_BUNDLED_MACOS_BUILD_CE791CD_2026-11-30.md`. A pasta extraída
anterior foi removida após conferir ambos os arquivos compactados.

Depois do build, o executável macOS foi iniciado com `HOME` e `NARA_HOME`
descartáveis. O Orca listou `Nara Agent 2c3cf5a` em execução e relatou janelas
visíveis, mas `get-app-state` retornou `permission_denied`: não conseguiu ler
uma janela de acessibilidade, inclusive após consultar as permissões, que
apareciam como concedidas, e tentar restaurar a janela. O único log do app
registrou o stamp esperado. O processo foi encerrado e o perfil removido.
Nessa primeira tentativa, a interface não pôde ser inspecionada.

Em uma segunda instância descartável, a superfície CUA leu a janela `Nara` do
mesmo pacote. A árvore de acessibilidade mostrou `NARA AGENT`, nova sessão,
compositor, controles de voz e o botão `Nara Office`. O backend passou de
`offline` para `checking` durante a observação. Antes de abrir o Office, o Mac
bloqueou e impediu o clique; a instância foi encerrada e o perfil removido.
Isso comprova a renderização inicial da janela, mas não a conexão concluída
do backend nem a navegação ou operação do Office.

Um smoke de processo empacotado, executado após esse bloqueio de tela, abriu o
Electron com `HOME`/`NARA_HOME` temporários, encontrou o gateway que ele lançou
e consultou o `/api/health` no listener desse processo. Resposta: HTTP 200,
`ok=true`, commit exato `2c3cf5af7b95f01d90985742054252ae9f037590`.
O script reproduzível é `scripts/smoke_bundled_desktop_macos.py`; ele aceita o
commit esperado, rejeitou um SHA deliberadamente errado e removeu os processos
e o perfil do próprio ensaio. Isso confirma Electron → gateway empacotado →
HTTP local, sem inferir da tela o estado de conexão do renderer ou do Office.

O smoke foi estendido no mesmo pacote com um token aleatório restrito ao perfil
temporário. A rota `/api/plugins/mission-control/state` recusou a consulta sem
token (HTTP 401). O CLI `nara` empacotado criou uma missão `draft`; a API
autenticada do Office mostrou exatamente essa missão. O CLI a mudou para
`planned` e a mesma API leu o novo estado. Os processos de teste e o perfil
foram removidos. Isso comprova CLI empacotado → armazenamento canônico →
gateway iniciado pelo Electron → projeção autenticada do Office. O ensaio não
clicou na rota visual nem verificou a reconexão da janela após queda.

O DMG não foi instalado. Este recibo não prova áudio acústico, autonomia geral
de desktop, ganho de equipe ou de aprendizado, assinatura/notarização, nem
failover remoto. Esses gates seguem com os estados documentados no datasheet;
a VPS pertence à etapa posterior.
