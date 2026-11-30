# Canário ZIP v3 — pré-registro antes de inferência

O ensaio v2 terminou `no_change` após 1/2 casos de prática. No caso `development-schema-v2`, o agente executor escreveu `zipfile://` antes de cada nome em `files`. O mesmo procedimento produziu nomes corretos em `development-order-v2`. O avaliador leu o `manifest.json` real e devolveu ambos os valores observado/esperado; a segunda geração recebeu esse feedback mas repetiu os passos. Portanto, a evidência indica uma falha da candidata/execução, sem bug determinístico no runner ou no contrato que justifique regraduar v2.

Este v3 é um novo experimento. Antes de executar qualquer modelo, ficam congelados:

- `evals/generated_curriculum/zip_metadata_panel_v3.json`: SHA-256 `d86691300da940684f806b14d85dd5a1d1c21cb9bc45f3ca078c80762fb21ca9`; dois casos de desenvolvimento e quatro de transferência;
- `evals/generated_curriculum/zip_metadata_canary_v3.json`: SHA-256 `756f75018caf7f2e8c458f97aabdc380bcdb05a4dd277e69d77deb92f5ebd94a`; três canários inéditos;
- avaliador ZIP `plugins/mission_control/study_oracle_zip.py`: SHA-256 `a60e86854b8f5ac4d1f871ec6a870aa6f638dc376f35cb905a07ecfa2872bec8`, inalterado em relação a v2;
- preflight `plugins/mission_control/study_procedure_contract.py`: SHA-256 `227e2b7ed9a1b783d1fa4d01a77995c6ed8484baa0bd933f649b023d56a08519`, inalterado em relação a v2.

O novo objetivo explicita que cada elemento de `files` deve ser o nome literal de `ZipInfo.filename`, sem prefixo `zipfile://` ou outro esquema URI. Isso é conteúdo de aprendizagem novo, não uma alteração do avaliador. O preflight ainda exige declaração das três chaves, ordenação e `manifest.json`. A prática lê o artefato JSON real, e só libera a transferência se **ambos** os casos de desenvolvimento tiverem nota 1. Os membros dos nove casos v3 são disjuntos dos painéis v1/v2 e entre si. A skill permanece `evaluation_only`: o estudo não deve publicá-la ou ativá-la.

Até este pré-registro não há nota real v3. Após o ensaio, arquivar hashes do protocolo e modelo, passos e notas por tentativa, início ou ausência de transferência, observações de canário e decisão. Não modificar casos ou avaliador após ver as saídas.
