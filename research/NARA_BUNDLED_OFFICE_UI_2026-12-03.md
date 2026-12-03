# Office visual no pacote macOS — 03/12/2026

O pacote bundled do commit `2c3cf5af7b95f01d90985742054252ae9f037590`
foi aberto com `HOME` e `NARA_HOME` descartáveis. A janela nativa `Nara`
renderizou o botão `Nara Office`; após o gateway conectar, esse botão abriu a
rota `#/nara-office`. A árvore de acessibilidade mostrou o painel Office, o
resumo com zero missões e a ausência de workers ativos.

O perfil novo ainda não tinha provider de modelo. A apresentação inicial de
configuração cobriu o app; o botão `I'll choose a provider later` a dispensou.
Depois disso, a captura visual mostrou o Office renderizado. O rodapé indicava
`Backend needs setup`, referente à conversa por modelo, enquanto a projeção de
missões seguia disponível pelo gateway local.

O CLI `nara` do **mesmo pacote e perfil** criou a missão descartável
`office-ui-smoke-9edb6062b723864a`, em estado `draft`. Sem reiniciar a janela,
o Office atualizou o contador para uma missão e exibiu o ID, objetivo e estado
`draft`. O botão `Cancel` abriu confirmação nativa. Após confirmar, o painel
mostrou `cancelled`; uma consulta independente por `nara mission show --events`
retornou `status=cancelled` e dois eventos. O app, o gateway destacado e o
perfil temporário foram encerrados e removidos.

Esta prova cobre a navegação e uma ação visual no Electron empacotado, com
estado persistido e conferido pelo CLI. O smoke automatizado separado comprova
CLI → gateway → API autenticada e recusa HTTP 401 sem token:
`research/NARA_BUNDLED_MACOS_BUILD_2C3CF5A_2026-12-02.md`. Nenhum LLM foi
configurado ou chamado neste ensaio; ele não prova conversa, voz acústica,
reconexão da janela após queda, apps arbitrários, assinatura ou instalação do
DMG.
