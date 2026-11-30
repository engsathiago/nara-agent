# ZIP v5 cloud: protocolo antes da inferência

Esta é uma nova tentativa de transferência no mesmo caminho de produção
`study-oracle-prepare` → `study-enqueue` → `study-work`. O v1–v4 local não
demonstrou promoção; o v5 não regradua esses resultados. O único modelo
planejado é `glm-5.3-flash:cloud` pela rota `ollama-cloud` do **AIAgent da
Nara** em `NARA_HOME` temporário. A chave existente da Athena será lida apenas
em memória pelo lançador local e passada como variável de ambiente ao processo,
sem entrar em `config.yaml`, no repositório ou no recibo.

## Congelamento

- Painel: `evals/generated_curriculum/zip_metadata_panel_v5.json`, SHA-256
  `91cd0dbe7755a0e2acb8117d17ed8ce2a856a1fbfec8fe5b095f3f5374f2e5d7`.
- Canário: `evals/generated_curriculum/zip_metadata_canary_v5.json`, SHA-256
  `a334c276cfb2656297d003129f465bc8fcb4b79eab4e793a4fe9c6023056e42c`.
- Runner: `evals/generated_curriculum/run_zip_study.py`, SHA-256
  `b4a915afde4c520309d86c6bef3f969052116b64dcc41878a241ff68c6c6735f`.
- Avaliador ZIP: `study_oracle_zip.py`, SHA-256
  `a60e86854b8f5ac4d1f871ec6a870aa6f638dc376f35cb905a07ecfa2872bec8`.
- Preflight: `study_procedure_contract.py`, SHA-256
  `227e2b7ed9a1b783d1fa4d01a77995c6ed8484baa0bd933f649b023d56a08519`.
- Feedback tipado: `study_development_feedback.py`, SHA-256
  `5f46ccf5ffe3eec51f4b61d16a1b1fe2ec7d321fc32d27f6d0fce16ec9820762`.

Dois casos de desenvolvimento ficam disponíveis para prática e revisão; quatro
casos de transferência e três canários permanecem reservados. Os nove IDs e
nomes de membro são distintos e não repetem nomes dos painéis v1–v4. O
avaliador exige um `manifest.json` com exatamente `files` (lista ordenada de
strings literais `ZipInfo.filename`), `total_file_bytes` inteiro e
`directory_count` inteiro. Uma lista de objetos, URI, contagem errada ou campo
extra recebe 0. A prática exige 2/2 com nota 1 antes da transferência.

O canário nativo é `evaluation_only`, exige nota 1 e ganho mínimo 0,1 frente ao
baseline. A ativação, caso ocorra inesperadamente no perfil descartável, será
revertida; nenhuma skill será publicada. A tentativa inteira tem limite de
2400 segundos no protocolo, 2700 segundos no supervisor, até três candidatas,
e retries transitórios desligados. Uma resposta sem nota invalida a prova
completa. Não mudar prompt, casos, modelo, critérios ou hashes após ver saídas;
não repetir inferência para conseguir aprovação.

A API cloud não oferece neste fluxo um digest imutável dos pesos. Congela-se
apenas o identificador servido; isso limita a reprodutibilidade e será
explicitado no resultado. Custos sem tarifa verificável permanecem `unknown`.
O ensaio só conta como capacidade aprendida se prática, transferência e
canário passarem nos critérios já congelados com recibos independentes. Caso
contrário, a candidata fica rejeitada.
