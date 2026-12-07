# Pacote Desktop local para o piloto incremental

Em 07/12/2026, `scripts/build-bundle.sh --variant bundled` terminou com exit 0
na árvore limpa `525eba16b783f88a4b729ad59c8b943cc8943fe9`. O stamp
`apps/desktop/build/install-stamp.json` registra `source=commit-build`,
`payload=bundled`, `dirty=false` e esse commit. A árvore Git voltou limpa
após o build.

| Artefato local | SHA-256 |
| --- | --- |
| `apps/desktop/release/NaraBundled-0.0.0-mac-arm64.dmg` | `84a731b942adab6bd4321128a5ed1c681fae4cf2d8477f77f1302a505238e0a1` |
| `apps/desktop/release/NaraBundled-0.0.0-mac-arm64.zip` | `0ff393a3dc8beaa28dfb3ad70dda420cc0f9ec1b1bcc2821e0e452a59b2a5f7d` |

`hdiutil verify` confirmou o checksum do DMG. O `.app` extraído foi copiado
para `/Applications/Nara Agent 525eba1.app`. Um smoke executado tanto no
bundle original quanto na cópia instalada confirmou: Electron iniciou seu
gateway empacotado, `/api/health` respondeu com o commit exato, o Office
recusou leitura sem token (HTTP 401), a CLI empacotada criou uma missão e a
projeção autenticada do Office mostrou os estados `draft` e `planned` após
transição. A CLI da cópia instalada respondeu `Nara Agent v0.0.0 ·
commit-build · 525eba16b783`. Os perfis temporários do smoke foram removidos.

O gateway do checkout local foi atualizado pelo `nara gateway start` e voltou
a aparecer como serviço supervisionado com a definição atual do `launchd`.

A inspeção visual da janela instalada foi tentada. O processo e a janela
`Nara` estavam presentes, mas a tela do Mac estava bloqueada; a superfície
de acessibilidade e a captura da janela ficaram indisponíveis. Esse gate
visual precisa ser repetido após desbloquear a máquina. O pacote não está
assinado nem notarizado; este é um piloto local, não um instalador público
pronto para distribuição. O smoke não executa conversa por LLM, microfone,
modelo acústico ou worker remoto.
