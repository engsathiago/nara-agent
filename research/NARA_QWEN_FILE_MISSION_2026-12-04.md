# Missão de arquivo com Qwen local — 04/12/2026

Um perfil descartável executou dois turnos reais de chat via gateway com
`qwen3.5:4b` no Ollama local: iniciar missão com critério de caminho absoluto e
SHA-256, depois adicionar uma tarefa na sintaxe explícita. Ambos os turnos
terminaram com uma chamada ao modelo cada. O `goal_judge` respeitou o prazo
local de 8 s, e o Kanban despachou o worker real. O worker usou `write_file`,
leu o arquivo e encerrou o cartão como `done`.

No ensaio com critério e tarefa alinhados, o pedido exigia exatamente os bytes
`Total: 42.` sem quebra de linha, SHA-256
`21154c16a35102ec6a03aa90b86bbfe4fe0380b3ebaf21ad6bc09051f5b951b0`.
O worker gravou `Total: 42.\n`, SHA-256
`88a15cb91601f0e7029fa8d5f981a49d423b1f7fbc2d3d0c0144179b513c5711`.
O cartão ficou `done`, mas a missão permaneceu `running`, com zero verificações:
o verificador independente não aprovou um resultado divergente. A prova terminou
em 166,52 s com status `failed`, motivo `worker finished without verified mission
completion`. Recibo local:
`/private/tmp/nara-live-matched-file/result.json` (SHA-256
`098e889ec4f580cb8e07df7e97859252fa33129f681856f5a410ac6756c5d620`).

Uma tentativa anterior não serve como teste de conclusão: seu próprio
protocolo calculava o SHA com quebra de linha enquanto a tarefa pedia o texto
sem ela. Também exigiu correção do wrapper Python descartável antes do dispatch.
Depois disso, o worker gravou os bytes da tarefa e encerrou o cartão, mas a
missão corretamente ficou aberta. O recibo dessa tentativa ficou em
`/private/tmp/nara-live-direct-task-postjudge/result.json` (SHA-256
`883c609a8783c3ecc3883fed4b86a8cfdfc8b09a8833cfd6c516c64d57ca0f58`).

O defeito de produto revelado pelo ensaio fechado era permitir que um worker
marcasse como pronta a única tarefa de uma missão com contrato de arquivo e hash
sem satisfazer esse contrato. O hook de `kanban_complete` foi corrigido depois
deste ensaio: a divergência é devolvida ao worker antes do fechamento, e o
verificador final relê os bytes. Uma matriz de sete testes com dispatcher e
worker reais, provedor roteirizado, cobriu correção, arquivo ausente, bytes
alterados e link simbólico; 19 testes relacionados também passaram. Este
recibo continua sem demonstrar conclusão da missão com LLM real após a correção,
nem confiabilidade longitudinal do modelo.
