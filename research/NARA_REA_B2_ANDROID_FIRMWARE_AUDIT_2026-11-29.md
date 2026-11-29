# REA B2: inventário Android e limite de firmware — 29/11/2026

Foi executado um incremento vertical de **inventário de contêiner** em
`evals/rea_android_archive_gate/`. A fixture própria é um ZIP determinístico
com extensão `.apk`; não é um aplicativo instalável. A Nara escolheu
`rea_android_static`, gravou missão e recibo, e o REA 6.7.0 produziu Evidence
real para duas inspeções em processos separados. Os dois arquivos internos
tiveram SHA-256 verificado, o grafo se repetiu, não houve contradição de
integridade e o arquivo original permaneceu inalterado. A missão foi concluída
após verificação independente. Resumo público:
`research/evidence/NARA_REA_B2_ANDROID_ARCHIVE_2026-11-29.json`.

O próprio REA declara que `inspect-artifact` inventaria entradas ZIP, sem
semântica específica de Android, e que não cobre APK Signing Block nem
comentário ZIP. A tentativa real de `inspect-android-package` retornou
`capability_unavailable`: falta um JAR `jadx-headless-mcp` 0.7.1 indicado por
`REA_JADX_MCP_JAR`. Não foram detectados JADX, apktool, adb ou Android SDK nesta
máquina. Para um próximo gate profundo, são necessários esse provider e uma
fixture APK válida com recursos binários e DEX, seguida de comparação
reproduzível da Evidence. Nenhum pacote foi instalado nesta auditoria.

`inspect-firmware-regions` retornou `capability_unavailable`: o provider REA
exige Linux e caminho absoluto de Binwalk em `REA_BINWALK_COMMAND`. O host é
macOS; Binwalk e runtime de contêiner local não foram detectados. Uma prova
futura requer host Linux, Binwalk configurado e imagem de firmware própria
com regiões/bytes esperados congelados antes da extração.

O incremento de contêiner passou na execução real; os testes focados passaram
(2/2), assim como `scripts/check --only health,ruff`. Isso **não** promove
Android profundo, firmware ou B2 geral a operacional.
