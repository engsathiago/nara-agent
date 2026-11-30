# Canário ZIP v4 — pré-registro antes de inferência

O v3 passou 2/2 casos de desenvolvimento e começou a transferência, mas um resultado sem nota interrompeu o segundo baseline. O resultado v3 permanece inconclusivo e não será regraduado nem reutilizado. A correção de runtime que preserva `max_iterations_reached` quando o resumo após uma ferramenta é vazio já está em `main` (`964453bd435d0d8ee7646e8d96a06f032f6a69e1`). O v4 é um novo ensaio, com nomes de membros inéditos.

Antes de qualquer chamada do modelo para v4, ficam congelados:

- `evals/generated_curriculum/zip_metadata_panel_v4.json`: SHA-256 `ab262c515cb3aa2b8773fc9d3854c1dfe7ad8053238af897b3d340089955c17c`; dois casos de desenvolvimento e quatro de transferência;
- `evals/generated_curriculum/zip_metadata_canary_v4.json`: SHA-256 `1e1eceeb8937b62acb450e4d483a11ed6b50d593236d494448d01e2f32ba7976`; três canários inéditos;
- avaliador `plugins/mission_control/study_oracle_zip.py`: SHA-256 `a60e86854b8f5ac4d1f871ec6a870aa6f638dc376f35cb905a07ecfa2872bec8`, idêntico ao v2/v3;
- preflight `plugins/mission_control/study_procedure_contract.py`: SHA-256 `227e2b7ed9a1b783d1fa4d01a77995c6ed8484baa0bd933f649b023d56a08519`, idêntico ao v2/v3.

O objetivo pede nomes literais `ZipInfo.filename` sem esquema URI e uma verificação do JSON escrito contra os membros regulares, as três chaves e contagens inteiras. O preflight ainda exige chaves, ordenação e `manifest.json`; a prática só libera transferência se ambos os casos receberem nota 1. O painel v4 não compartilha nomes de membros com v1, v2 ou v3 nem entre seus próprios casos. Uma chamada de avaliação sem nota, inclusive por timeout ou erro de runtime, invalida a prova completa; ela não vira nota zero ou um. O canário nativo exige `minimum_score=1`, `minimum_gain=0.1` e permanece `evaluation_only`, sem publicação/ativação automática de skill.

O ensaio deve usar `qwen3.5:4b` no Ollama local, perfil descartável e nenhuma inferência concorrente com o gate desktop. Ainda não há nota real v4 neste pré-registro. Depois da execução, arquivar hashes de protocolo/modelo, candidato, notas individuais de desenvolvimento, baseline/candidata em toda a transferência e canário, e decisão de admissão ou rejeição. Não alterar casos ou avaliador após ver saídas.
