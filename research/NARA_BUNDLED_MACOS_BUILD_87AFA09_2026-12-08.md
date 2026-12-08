# Pacote macOS bundled de desenvolvimento — 08/12/2026

O comando `scripts/build-bundle.sh` terminou com código 0 em um checkout limpo de
`87afa09ce77ca7d7dae332de519e025f5f51a131` (Apple Silicon). O carimbo dentro
do ZIP identifica esse commit, `dirty=false`, `payload=bundled` e
`distribution=desktop-app`. O app contém `agent-payload/manifest.json` e usa o
identificador `io.github.engsathiago.nara-bundled-87afa09`.

Artefatos locais ignorados pelo Git, em `apps/desktop/release/`:

| Arquivo | SHA-256 | Verificação |
| --- | --- | --- |
| `NaraBundled-0.0.0-mac-arm64.zip` | `ef903301412c135d7f6f99535624b56820fb15838430b89ec55a559cbca9ba0c` | `unzip -tq`: sem erros |
| `NaraBundled-0.0.0-mac-arm64.dmg` | `9cae8f7d9fcc0bf825052c7c7cb488ecbfbb7774afcd3dcd646dfe4da586cb45` | `hdiutil verify`: checksum válido |

O construtor verificou o manifesto do payload e os hashes dos seus componentes
antes de empacotar. A árvore Git continuou limpa após o build. O pacote não foi
assinado nem notarizado. Nenhum app foi instalado, aberto ou atualizado neste
ensaio; disponibilidade das capacidades em uma instalação real, preservação de
dados e rollback continuam no gate de distribuição. Este recibo prova a
construção e a integridade do arquivo local, não o funcionamento do produto.
