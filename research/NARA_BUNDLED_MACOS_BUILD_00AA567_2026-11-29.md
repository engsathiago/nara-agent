# Build macOS bundled com Nara Office ao vivo: 00aa567

Fonte limpa: `00aa56716c091ea91274120335d03d5ebeac6f0a` (PR #151 já integrado).
Este é um recibo histórico: o build posterior de `7056d6c` substituiu os arquivos
de mesmo nome em `apps/desktop/release/`. Os hashes abaixo pertencem apenas ao
pacote `00aa567`; os hashes dos arquivos locais atuais estão no
`NARA_BUNDLED_MACOS_BUILD_7056D6C_2026-11-30.md`.
`scripts/build-bundle.sh --variant bundled` terminou com exit 0. O stamp
`apps/desktop/release/mac-arm64/Nara Agent 00aa567.app/Contents/Resources/install-stamp.json`
registra `dirty=false`, `source=commit-build`, payload `bundled`, Python 3.14.9
e o commit exato. Este pacote prova esse commit, não mudanças posteriores da main.

| Artefato local | SHA-256 |
| --- | --- |
| `apps/desktop/release/NaraBundled-0.0.0-mac-arm64.dmg` | `2d35402406f7a43d2f3a69603361df2144db27d890affad04527dddce8b6d2f6` |
| `apps/desktop/release/NaraBundled-0.0.0-mac-arm64.zip` | `f71a40923995a5a22659ffc994c53b86fc4b9e3503ea01fc13aa0fee21fad630` |

`hdiutil verify` aprovou o DMG; `zipinfo -t` leu 130.515 entradas e
3.899.802.165 bytes descompactados. O CLI do `.app`, executado com `HOME`,
`NARA_HOME` e `PATH` mínimos descartáveis, reportou `Nara Agent v0.0.0 ·
commit-build · 00aa56716c09`. Em processos separados, criou a missão
`packaged-office-00aa567`, fez `draft → planned` e releu `planned`, versão 2.

O Electron empacotado abriu no mesmo perfil de teste. Orca Computer Use leu a
janela por acessibilidade, acionou `Nara Office` e viu a missão criada pelo
CLI, os contadores 1 missão/1 ativa/0 workers, a sala 2D com a mesa da Nara e
o estado vazio honesto da atividade de ferramentas. O onboarding opcional
foi dispensado. A [captura](evidence/nara_office_packaged_00aa567.png) foi
feita depois disso; contém apenas a missão sintética. A instância Electron
e o gateway descartável foram encerrados após o teste.

O DMG foi montado somente para leitura. O primeiro `nara --version` direto do
volume levou cerca de 100 segundos para retornar; a segunda invocação levou
0,06 segundo. A causa da latência fria não foi estabelecida. O volume foi
desmontado normalmente. Esta medição impede prometer uma primeira abertura
rápida, embora o comando tenha terminado com sucesso.

O pacote não foi assinado com Developer ID nem notarizado. O perfil de smoke
não tinha provider de modelo configurado; portanto a janela mostrou o aviso
de setup e não houve conversa por modelo, wake word, missão multiagente ativa
ou prova de autonomia Desktop neste teste. VPS continua como etapa separada.
