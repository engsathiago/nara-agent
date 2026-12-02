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

Este build não foi aberto graficamente nem instalado a partir do DMG. Não
prova áudio acústico, autonomia geral de desktop, ganho de equipe ou de
aprendizado, assinatura/notarização, nem failover remoto. Esses gates seguem
com os estados documentados no datasheet; a VPS pertence à etapa posterior.
