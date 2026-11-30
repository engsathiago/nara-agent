# Canário ZIP v2 — pré-registro antes de inferência real

O v1 encontrou ganho na transferência, mas regressão de ordenação no canário e uma candidata que descreveu a chave errada `sorted_paths`. Este é um **novo experimento**. Os casos v1 e suas notas permanecem congelados; nenhum caso v1 será reutilizado como prova reservada.

Antes de qualquer chamada de modelo para v2, foram congelados:

- `evals/generated_curriculum/zip_metadata_panel_v2.json`: SHA-256 `6e171ffed60ac0138fd7e6380e782dc54b2619befd87611b060d71b478ae3f23`; dois casos de desenvolvimento e quatro de transferência;
- `evals/generated_curriculum/zip_metadata_canary_v2.json`: SHA-256 `1313bc32f9246a8fc44a9265a642bde4db84f81c3ba8ff325222460306306ac9`; três canários com membros novos;
- avaliador ZIP `plugins/mission_control/study_oracle_zip.py`: SHA-256 `a60e86854b8f5ac4d1f871ec6a870aa6f638dc376f35cb905a07ecfa2872bec8`, idêntico ao ensaio v1;
- preflight `plugins/mission_control/study_procedure_contract.py`: SHA-256 `227e2b7ed9a1b783d1fa4d01a77995c6ed8484baa0bd933f649b023d56a08519`.

O protocolo manual congela o contrato de saída antes da pesquisa. Cada candidata precisa incluir uma etapa que declare juntas as chaves JSON `files`, `total_file_bytes` e `directory_count`, uma etapa que ordene `files` e outra que escreva `manifest.json`. Uma candidata que falhe no preflight recebe feedback de desenvolvimento sem abrir transferência. O preflight é sintático: ele não garante execução correta. Dois ZIPs de desenvolvimento têm membros intencionalmente fora da ordem lexicográfica; o avaliador original lê o `manifest.json` produzido e reprova chaves ou ordem erradas antes de abrir os casos reservados. O canário continua `evaluation_only`: mesmo um resultado positivo não publica a skill automaticamente após um único ensaio.

Os testes locais do painel e do caminho vertical passaram 5/5; `scripts/check --staged` passou 16/16. Nenhum escore real do v2 foi medido neste pré-registro. O novo estudo deverá arquivar versão, hashes, modelo/digest, notas individuais e status da skill sem recalibrar o avaliador após observar saídas.
