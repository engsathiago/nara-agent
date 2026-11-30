# ZIP v7 cloud: primeira prática não executada

O protocolo foi congelado no commit
`029cc3ed2a029e1e773be259154e8fecd06bb82f` antes da única tentativa.
O ensaio encontrou três fontes, selecionou uma fonte oficial, gerou uma
candidata de procedimento e aprovou o preflight sintático. A seleção e a
geração reportaram `ollama-cloud/glm-5.3`, o mesmo modelo solicitado. Não
há digest de pesos imutáveis.

A primeira avaliação de desenvolvimento falhou antes da chamada ao agente:
`ProcessEvaluator` removeu `OLLAMA_API_KEY` ao criar o subprocesso isolado.
O oráculo cloud rejeitou a execução sem credencial. Isso é um erro de
propagação no harness de avaliação, não nota de competência. Nenhuma prática
foi pontuada; transferência e canário não começaram; nenhuma skill foi
promovida. O runner saiu 1 e o job ficou `failed`. O custo permaneceu
desconhecido, não zero. Os arquivos de configuração e recibos examinados
não contêm a chave.

Esta tentativa não será repetida nem regraduada. A correção do harness terá
teste e um painel reservado posterior, distinto, antes de nova inferência.
Recibo resumido em `research/evidence/NARA_ZIP_CLOUD_V7_2026-11-29.json`.
