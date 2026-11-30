# Build local macOS bundled: b98df30

Fonte limpa: `b98df30ee6760052dd4b1df05f4723fb77ebc988`, após PRs #141–#143.
`scripts/build-bundle.sh --variant bundled` terminou com exit 0 em 29/11/2026.
O stamp dentro de `Nara Agent b98df30.app` registra `dirty=false`,
`source=commit-build`, payload `bundled`, Python 3.14.9 e o commit exato.

Artefatos locais em `apps/desktop/release/`:

| Arquivo | SHA-256 |
| --- | --- |
| `NaraBundled-0.0.0-mac-arm64.dmg` | `839ce4fd5c781eec63560f66c4fd385368718cd2bf14a89ea9f503d9df11122d` |
| `NaraBundled-0.0.0-mac-arm64.zip` | `9f050486c29b0726ad2d016bb8a066e6ddf6c0b538aeedf1acbeaca7e7e98514` |

`hdiutil verify` declarou o DMG válido. `zipinfo -t` leu 130.504
entradas, 3.899.755.315 bytes descompactados. O CLI de dentro do `.app`,
com `HOME`, `NARA_HOME` e `PATH` mínimos descartáveis, reportou
`Nara Agent v0.0.0 · commit-build · b98df30ee676`. Em processos separados,
criou a missão `packaged-smoke-b98df30`, mudou `draft → planned` e reabriu
com dois eventos (`mission.created`, `mission.status_changed`), sem erro.
O DMG também foi montado somente para leitura. A primeira invocação de
`nara --version` diretamente do volume excedeu 60 s, sem diagnóstico conclusivo;
a segunda terminou em 1,5 s com versão e commit corretos. O volume foi
desmontado normalmente. Assim, a execução direta do DMG foi observada, mas
o tempo de primeira abertura ainda requer investigação antes de prometer
inicialização rápida.
O executável Electron do `.app` foi iniciado com `HOME`, `NARA_HOME` e
`user-data-dir` descartáveis. O Orca Computer Use leu a janela `Nara`,
acionou o botão `Nara Office`, descartou o onboarding opcional e confirmou
na árvore AX e na captura de tela o Office com quatro contadores zero e
`No missions recorded yet`. A instância de teste foi encerrada. A interface
abriu e renderizou o estado vazio real; esta prova não cobre conversa com
modelo nem conexão de gateway em operação nesse perfil.

Este é um build local de validação. A interface Electron empacotada ainda não
foi testada com uma missão ativa pela UI, e o aplicativo não recebeu assinatura Developer ID
nem notarização. O macOS usou o ícone `.icns` porque `actool`/Xcode 26 não
estavam disponíveis. O teste de Linux/VPS pertence à etapa posterior acordada
com o proprietário. O build não prova os gates ainda negativos de voz,
aprendizado ou controle desktop por LLM.
