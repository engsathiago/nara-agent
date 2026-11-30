# ZIP v7 cloud: protocolo registrado antes do ensaio

O v5 falhou na seleção de fontes antes da prática. O v6 parou antes de obter
fontes porque a rota cloud não oferece custo verificável para o teto em USD.
Nenhum deles será repetido ou regraduado. O v7 usa nove casos inéditos e
avalia o pipeline completo sem teto monetário. O custo real será relatado
como `unknown` se o provedor não fornecer dados verificáveis; ausência de
estimativa não significa custo zero. Este ensaio é único e descartável.

## Identidade e entradas congeladas

- Modelo solicitado em todas as fases: `ollama-cloud/glm-5.3` via Nara.
  O modelo servido deve ser lido das respostas/recibos. Não há atestado de
  pesos imutáveis sem digest do provedor.
- Painel de desenvolvimento e transferência SHA-256
  `919405a17d51edde9db84bf3c99256f3d4b8888f56360ea154b531c2b4b2a45a`.
  Dois casos de desenvolvimento e quatro reservados; nenhum caso ou nome
  de membro reaproveita v1-v6.
- Canário SHA-256
  `d1a9659a304fbd3f9649fccbf2ec24a6d8ce0dea2463051aa84f87a780504e60`.
  Três casos inéditos, separados de desenvolvimento/transferência.
- Runner SHA-256
  `eaf34c7aa410f2b9c6e543b3266d922d5783f16250c74326406eb49153cdbdc6`.
- Preparador de oráculo SHA-256
  `4c0a3a9a31f62f1246ca2ed34808bc12a94fb6281542d09e3b2bbca6feaf4ed1`.
- Oráculo ZIP SHA-256
  `a25dd6213d2cde3084c49010275b792cf886e2bfa5da86c742b043b699ca8e6c`.
- Seleção de fontes SHA-256
  `55efaff9b0ca19505583129bac10b6811ec3d087b4901ce8041d38acb2b52a5d`.
- Preflight do procedimento SHA-256
  `227e2b7ed9a1b783d1fa4d01a77995c6ed8484baa0bd933f649b023d56a08519`.
- Feedback de desenvolvimento SHA-256
  `5f46ccf5ffe3eec51f4b61d16a1b1fe2ec7d321fc32d27f6d0fce16ec9820762`.

O oráculo agora pode usar a mesma rota cloud solicitada ao estudo; a chave é
herdada por variável de ambiente em memória. Exportação de oráculo, perfil,
configuração e artefatos não contêm a chave. Sem chave o oráculo falha antes
de criar configuração. O modo local existente mantém o comportamento anterior.

## Critério e limites

`manifest.json` deve conter exatamente `files` (lista ordenada de strings
`ZipInfo.filename` de membros regulares), `total_file_bytes` (inteiro de
bytes descompactados) e `directory_count` (inteiro). Uma candidata só passa
à transferência após 2/2 notas 1 em desenvolvimento. Os quatro casos
reservados devem passar; os três canários exigem nota 1 e ganho mínimo 0,1
contra baseline. O canário é `evaluation_only`; não há promoção persistente.
Qualquer execução sem nota invalida a prova. A ativação temporária inesperada
será revertida.

Limites do código: no máximo uma seleção estruturada de fonte, três gerações
de procedimento, 14 avaliações de desenvolvimento/transferência e seis
avaliações de canário (baseline/candidata), cada agente oráculo com até seis
turnos e 105 segundos de orçamento interno. Pesquisa: até quatro chamadas
web e 120 segundos. Prazo do protocolo: 2400 segundos; supervisor: 2700
segundos. Retries transitórios: zero. Uma única invocação do ensaio, sem
reinício oportunista. Não existe limite rígido em USD nesta rota.

O código, hashes e critérios devem estar em commit antes de qualquer
inferência. Resultado positivo exige recibos de prática, transferência,
canário e verificação; sem isso, registrar a falha e nenhuma aprendizagem.
