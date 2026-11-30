# Ganho medido no ZIP e limite da prova

O estudo local v1 obteve **2/4 → 4/4** nos casos reservados de transferência do painel ZIP. A diferença média foi **+0,50**, sem regressões nesses quatro casos. No canário nativo separado, o placar foi **2/3 → 2/3**, com regressão no journal. A skill permaneceu inativa. Há evidência positiva de ganho nesse painel de transferência e negativa para a admissão da skill.

| Ensaio com qwen3.5:4b | Desenvolvimento | Transferência | Canário nativo |
| --- | --- | --- | --- |
| v1 | 1/1 | +0,50 nos quatro pares | Ganho zero; uma regressão |
| v2 | 1/2 | Não iniciado | Não iniciado |
| v3 | 2/2 | Primeiro par 0→1; chamada seguinte sem nota | Não iniciado |
| v4 | 1/2 | Não iniciado | Não iniciado |

O ensaio anterior chamado “painel v7” também marcou 2/4 → 4/4, usando exatamente o arquivo de transferência do v1. O baseline do ensaio anterior acertou handover e errou export; no v1 ocorreu o inverso. Só o ganho em snapshot apareceu nos dois pares de execuções. Os resultados agregados mostram repetição do ganho no mesmo painel, com variabilidade por caso. Não ampliam a amostra para oito casos inéditos.

A regressão no journal está localizada no artefato: a candidata devolveu os três nomes corretos em ordem incompatível com o contrato. No v2, a prática registrou prefixo URI nos nomes. No v4, registrou objetos no lugar de strings. Nos dois últimos, a segunda geração reproduziu os passos da primeira apesar do feedback. Esses recibos localizam a primeira barreira observada; não isolam uma causa interna do modelo. No v3, cinco chamadas e cinco respostas de terminal antecederam uma falha de runtime sem nota. Essa ocorrência não foi convertida em erro semântico.

O script `python -m evals.generated_curriculum.audit_local_zip_receipts` confere os hashes das quatro duplas de painéis e quatro arquivos brutos compactados. Ele lê as notas já atribuídas ao desenvolvimento e à transferência nesses arquivos e as observações do canário v1 no recibo compacto. Não executa o oráculo nem regradua as saídas. O resultado está em `research/evidence/NARA_ZIP_LOCAL_RECEIPT_AUDIT_2026-11-30.json`.

## Condições para nova inferência

O baseline local identificado é o agente sem candidata, com o mesmo digest de qwen3.5:4b registrado nos quatro ensaios, terminal como única ferramenta do executor, seis turnos, 105 segundos de orçamento por execução e limite externo de 110 segundos. A mudança autorizada entre os braços é a apresentação da candidata segundo o protocolo de cada fase. O modo de instrução na transferência e a skill carregada no canário são exposições diferentes. As fontes de estudo configuradas são a documentação pública de zipfile e seu fonte de documentação no repositório CPython.

Os protocolos v1–v4 já encerraram; v5–v8 fixam modelos cloud. O executor ZIP configura terminal local. O perfil temporário isola o estado da Nara, mas não estabelece confinamento dos comandos gerados. Nesta auditoria, nenhum modelo foi chamado, nenhum novo caso foi criado e o runner TAR permaneceu desativado. Uma nova prova exige um executor com isolamento verificado, calibração em desenvolvimento separado e pré-registro de material reservado independente antes de qualquer nova geração. Até lá, o resultado de admissão permanece negativo.
