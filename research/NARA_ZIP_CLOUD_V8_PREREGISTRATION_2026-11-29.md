# ZIP v8 cloud: protocolo registrado antes do ensaio

v5-v7 permanecem negativos e não serão repetidos ou regraduados. O v7
encontrou uma falha determinística: o `ProcessEvaluator` retirava a
credencial do subprocesso do oráculo antes da primeira prática. O v8 corrige
somente essa passagem em um ambiente isolado. Apenas os hashes exatos do
oráculo ZIP preparado para este ensaio podem receber `OLLAMA_API_KEY`; outros
avaliadores continuam sem ela. Ausência de chave falha antes de iniciar o
avaliador. Nenhum valor da chave será escrito em código, configuração,
artefatos ou recibos.

## Entradas congeladas

- Modelo solicitado: `ollama-cloud/glm-5.3` para seleção de fonte, geração e
  execução do oráculo. O recibo registrará o modelo reportado por cada fase;
  nome de modelo não atesta digest de pesos imutáveis.
- Painel v8 SHA-256
  `74d3dcf0330324d81b4d9abcd493f064d45e97da433045c7cfc988988710adc7`:
  dois casos de desenvolvimento e quatro de transferência reservados.
- Canário v8 SHA-256
  `406d1bc1c7d56faef123908cfc098f124b135ec8e00452b558b5fd6e7b363b77`:
  três casos inéditos. Nenhum ID/nome de membro repete v1-v7.
- Runner SHA-256
  `03e536934de073562e485e509997bb1ae1e7687e7564d6075adf6b3fc7253f67`.
- Propagação limitada em `learning_runner.py` SHA-256
  `63f90be23951ced68e0d9cb4c69078a4d070cedd51886174be5540dfea1eb225`.
- Preparador de oráculo SHA-256
  `4c0a3a9a31f62f1246ca2ed34808bc12a94fb6281542d09e3b2bbca6feaf4ed1`.
- Oráculo ZIP SHA-256
  `a25dd6213d2cde3084c49010275b792cf886e2bfa5da86c742b043b699ca8e6c`.
- Seleção de fonte SHA-256
  `55efaff9b0ca19505583129bac10b6811ec3d087b4901ce8041d38acb2b52a5d`.
- Preflight SHA-256
  `227e2b7ed9a1b783d1fa4d01a77995c6ed8484baa0bd933f649b023d56a08519`.
- Feedback SHA-256
  `5f46ccf5ffe3eec51f4b61d16a1b1fe2ec7d321fc32d27f6d0fce16ec9820762`.

## Critérios e limites

O arquivo `manifest.json` deve ter exatamente as chaves `files`,
`total_file_bytes` e `directory_count`. `files` é a lista lexicográfica de
strings `ZipInfo.filename` dos membros regulares; os dois contadores são
inteiros, com bytes descompactados. Exigir 2/2 notas 1 em desenvolvimento,
4/4 em transferência e 3/3 em canário. O canário compara baseline e
candidata, pede nota 1 e ganho mínimo 0,1, e é `evaluation_only`.
Ativação temporária inesperada será revertida. Qualquer caso sem nota não
conta como aprovação.

Limites máximos: uma seleção estruturada de fonte; três gerações de
procedimento; 14 avaliações de desenvolvimento/transferência; seis
avaliações de canário; seis turnos e 105 segundos por agente do oráculo;
quatro chamadas web e 120 segundos de pesquisa; 2400 segundos no protocolo,
2700 no supervisor. Retries transitórios: zero. Apenas uma invocação v8.
Não há limite rígido em USD. Se o provedor não trouxer preço verificável,
`cost_status=unknown`, sem inferir gasto zero.

Código, hashes e critérios devem estar em commit antes da inferência.
Prática, transferência e canário precisam de recibos completos para qualquer
alegação de aprendizagem. Se falhar, nenhuma skill será promovida.
