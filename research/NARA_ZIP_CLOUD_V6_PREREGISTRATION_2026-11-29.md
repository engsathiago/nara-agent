# ZIP v6 cloud: protocolo congelado antes da inferência

O v5 falhou na comparação estruturada das fontes antes de praticar. Seu
resultado permanece negativo. O v6 testa uma hipótese distinta: usar
`glm-5.3` (não a variante Flash) pela rota `ollama-cloud` do **AIAgent da
Nara**, com diagnóstico de falha de geração por código fixo. O nome `glm-5.3`
foi observado como modelo efetivo de um one-shot da Athena, mas isso **não**
atesta a identidade da futura resposta da Nara. O recibo separará modelo
solicitado, modelo reportado pela resposta e evidência de pesos imutáveis
(indisponível se o provedor não oferecer digest).

## Entradas e critérios congelados

- Painel `zip_metadata_panel_v6.json` SHA-256
  `8ad6bd40c483bfb5f049dc46cbfdb1053c5feaeff58e44fb5c653c8f9721f615`:
  dois casos de desenvolvimento e quatro reservados de transferência,
  incluindo ZIP vazio e nomes Unicode inéditos.
- Canário `zip_metadata_canary_v6.json` SHA-256
  `f4b8282e2db98c4205ebd19aeff0563dc62e40824217344abae1f4d3a124cab5`:
  três casos inéditos, separados de desenvolvimento e transferência.
- Runner `run_zip_study.py` SHA-256
  `2e3965656c302783fd7d8f11aec6539875ce75ba0af237ca34d29602e1dc0343`.
- Seleção de fontes `study_source_selection.py` SHA-256
  `55efaff9b0ca19505583129bac10b6811ec3d087b4901ce8041d38acb2b52a5d`.
- Avaliador ZIP `study_oracle_zip.py` SHA-256
  `a60e86854b8f5ac4d1f871ec6a870aa6f638dc376f35cb905a07ecfa2872bec8`.
- Preflight `study_procedure_contract.py` SHA-256
  `227e2b7ed9a1b783d1fa4d01a77995c6ed8484baa0bd933f649b023d56a08519`.
- Feedback tipado `study_development_feedback.py` SHA-256
  `5f46ccf5ffe3eec51f4b61d16a1b1fe2ec7d321fc32d27f6d0fce16ec9820762`.

O painel exige `manifest.json` com exatamente três chaves: `files` como lista
lexicográfica de strings literais `ZipInfo.filename` para membros regulares,
`total_file_bytes` como inteiro de bytes descompactados e `directory_count`
como inteiro. Uma candidata só inicia transferência após 2/2 notas 1 em
desenvolvimento. Os quatro casos reservados e três canários não entram em
feedback. O canário é `evaluation_only`, exige nota 1 e ganho mínimo 0,1
contra o baseline; ativação inesperada em perfil descartável será revertida.
Qualquer resposta sem nota invalida a prova. Nenhuma falha anterior será
regraduada.

Limites: até três candidatas, 2400 segundos no protocolo, 2700 segundos no
supervisor, retries transitórios desligados, orçamento de **USD 2,00 para
parcelas estimáveis** no gap. O preço real da Ollama Cloud pode ser
desconhecido; esse limite monetário não é rígido e pode ser ultrapassado por
chamadas sem tarifa/uso verificável. O custo final terá estado `unknown`
quando não houver preço. Não se declara gasto zero por ausência de estimativa.

O perfil e todos os artefatos são temporários. A chave Ollama Cloud já
autorizada pelo proprietário será lida da Athena apenas em memória e enviada
ao subprocesso por variável de ambiente; não será escrita em configuração,
código, logs ou recibos. Os hashes e este protocolo devem ser commitados antes
da única execução. Depois da resposta, não alterar modelo, prompt, casos,
critério ou prazos e não repetir para obter aprovação. O gate só passa com
prática, transferência, canário, verificação e recibos completos. Se falhar,
nenhuma skill é promovida.
