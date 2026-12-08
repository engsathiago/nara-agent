# Pacote macOS bundled de desenvolvimento — 08/12/2026

O comando `scripts/build-bundle.sh` terminou com código 0 em um checkout limpo de
`0bfbfa156f6ad43f18ab37b68c6bd0535bea2965` (Apple Silicon). O carimbo em
`Nara Agent 0bfbfa1.app/Contents/Resources/install-stamp.json` registra esse
commit, `dirty=false`, `payload=bundled` e `distribution=desktop-app`. O pacote
contém o runtime Python e as ferramentas fixadas pelo construtor.

Artefatos locais ignorados pelo Git, em `apps/desktop/release/`:

| Arquivo | SHA-256 | Verificação |
| --- | --- | --- |
| `NaraBundled-0.0.0-mac-arm64.zip` | `23e89dc60c97ef9f137ef13638af020d8e5ecf8b24742ec6995a4d6a87c9c0df` | `unzip -tq`: sem erros |
| `NaraBundled-0.0.0-mac-arm64.dmg` | `fefe84ff164d70abeaf4a5d495d82a2da91d51fc9d52eedf23bd149db7bb0734` | `hdiutil verify`: checksum válido |

O construtor verificou o manifesto do payload e os hashes dos componentes. A
árvore Git permaneceu limpa após o build. Os arquivos não foram assinados nem
notarizados, e o aplicativo não foi instalado ou aberto nesta entrega. A
instalação em perfil isolado, o fluxo vertical real e os demais gates estão
separados em `docs/NARA_ACCEPTANCE_LEDGER.md`.
