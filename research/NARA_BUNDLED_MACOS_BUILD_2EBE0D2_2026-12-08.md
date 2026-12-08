# Pacote macOS bundled de desenvolvimento — 08/12/2026

`scripts/build-bundle.sh` concluiu em checkout limpo do commit de código
`2ebe0d230836bb9ef62a5fb5159ab687b3e68151` (Apple Silicon). O arquivo
`Nara Agent 2ebe0d2.app/Contents/Resources/install-stamp.json` registra esse
commit, `dirty=false`, `payload=bundled` e `distribution=desktop-app`.

Artefatos locais ignorados pelo Git em `apps/desktop/release/`:

| Arquivo | SHA-256 | Verificação |
| --- | --- | --- |
| `NaraBundled-0.0.0-mac-arm64.zip` | `2b516cb44f5d5211fc4510e8550a3101f786ee8456aca6c792cecde5b7acd29e` | `unzip -tq`: sem erros |
| `NaraBundled-0.0.0-mac-arm64.dmg` | `22c09f1a62379c0d6a512a84036a29dd6bc5bb21733e3b4d79dc86f656138ee7` | `hdiutil verify`: checksum válido |

O construtor também verificou o manifesto e os hashes dos componentes do
runtime incluído. A árvore Git permaneceu limpa. O app não foi instalado ou
aberto nesta etapa; o pacote não foi assinado nem notarizado. A integridade
do arquivo não prova os gates de voz real, aprendizado ou operação instalada.
