# Build macOS bundled: Office com expiração e troca de agente

Recibo histórico: os caminhos fixos abaixo foram substituídos pelo build
`ce791cd`, documentado em `NARA_BUNDLED_MACOS_BUILD_CE791CD_2026-11-30.md`.
Os hashes desta página identificam apenas o artefato anterior.

Fonte limpa: `7056d6c59687775b7854b7365b93862dc948fe24` (PR #159 integrado).
`scripts/build-bundle.sh --variant bundled` terminou com exit 0. O stamp do
`.app` registra esse commit exato, `dirty=false`, `source=commit-build`, payload
`bundled` e Python 3.14.9. O build inclui o Office com transições de lease e
o modo opcional de workers de memória com escopo próprio. O teste abaixo cobre
somente o CLI e a projeção visual, não executa esse modo de memória.

| Artefato local | SHA-256 |
| --- | --- |
| `apps/desktop/release/NaraBundled-0.0.0-mac-arm64.dmg` | `ec02f2306bcf925ad94276274144b74fdb5aff3641c13de73caecf22bf384815` |
| `apps/desktop/release/NaraBundled-0.0.0-mac-arm64.zip` | `775142f309779ef12bd57dd89cf847f5aa04d60c513c32b6cec4997cc3c54e0e` |

`hdiutil verify` aprovou o DMG. `zipinfo -t` leu 130.546 entradas, com
3.900.280.823 bytes descompactados. Os artefatos compartilham nomes com builds
anteriores; estes hashes identificam o build desta rodada, enquanto o recibo de
`00aa567` permanece histórico.

Com `HOME` e `NARA_HOME` descartáveis, o CLI dentro do `.app` reportou
`Nara Agent v0.0.0 · commit-build · 7056d6c59687`. Ele criou a missão
`packaged-office-7056`, passou por `draft → planned → running` e vinculou a
tarefa `t_7ab7ce45`. O Python do próprio payload registrou uma lease para
`agente-nara-um` com TTL de um segundo. O Electron empacotado abriu o mesmo
perfil e sua rota Nara Office mostrou 1 missão, 1 ativa, 0 workers presentes
e o primeiro agente como `Offline`. Depois, o mesmo runtime registrou uma
segunda lease para `agente-nara-dois` na mesma tarefa. A janela passou a
mostrar 1 worker presente e o histórico de substituição do primeiro agente.

A [captura do Office](evidence/nara_office_packaged_7056d6c.png) foi obtida
via árvore de acessibilidade e screenshot do aplicativo nativo. Nela, `Working`
descreve a lease atual; as duas leases foram inseridas pelo teste para verificar
a projeção e **não provam execução de modelo nem delegação autônoma**. O painel
de atividade de ferramentas permaneceu honestamente vazio. O perfil não tinha
provider configurado e mostrou `Backend needs setup`. A instância Electron e o
gateway de teste foram encerrados depois da captura.

O pacote não foi assinado com Developer ID nem notarizado. Esta rodada não
testou instalação pelo DMG montado, microfone, wake word, conversa por modelo,
ganho de aprendizado, autonomia geral no Desktop ou VPS. A montagem do DMG e
o primeiro lançamento frio foram medidos separadamente no recibo `00aa567`;
nenhuma latência de primeira abertura foi inferida deste build.
