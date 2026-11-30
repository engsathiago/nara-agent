# ZIP v6 cloud: orçamento desconhecido bloqueou antes do modelo

O protocolo foi congelado no commit
`c4fe13baaa71aeedf6b70a4804eafd2d1b6da51f` antes da única tentativa.
O runner pediu `ollama-cloud/glm-5.3` em perfil descartável, com USD 2,00 de
orçamento estimável. A pesquisa parou no primeiro passo: `research cost is
unverifiable for a monetary-budgeted gap`. Isso é o bloqueio correto do
`StudyResearch` quando existe teto em dólares e a rota não dispõe de preço
confiável. Nenhuma fonte foi obtida, e a seleção de fontes, prática,
transferência e canário não começaram.

O modelo **solicitado** foi `glm-5.3`. Nenhuma resposta reportou modelo
**servido**, e não há atestado de pesos/digest; portanto não se atribui este
resultado ao modelo. O worker saiu 0 ao registrar o job falho, e a correção
de runner fez a invocação externa sair 1. Nenhuma skill foi ativada. O custo
permanece desconhecido, sem inferir gasto zero. A chave não apareceu em
configuração, resumo, stdout, stderr ou logs do perfil.

Esta tentativa não será repetida nem regraduada. O v6 prova o fail-closed do
orçamento, não aprendizado. Um painel novo só pode omitir teto em USD se
declarar explicitamente que o custo monetário não é limitado, usando limites
de chamadas/tempo e mantendo `cost_status=unknown`; ou deve obter preço
verificável antes de prometer um teto. Evidência resumida em
`research/evidence/NARA_ZIP_CLOUD_V6_2026-11-29.json`.
