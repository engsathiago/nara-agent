# Ordem de conclusão da missão de arquivo — 07/12/2026

O piloto Qwen de 07/12 concluiu corretamente o arquivo, mas sua trilha mostrou
uma janela de falha: o recibo `kanban_complete` foi preparado no evento 11,
a missão virou `completed` no evento 16 e o recibo só foi confirmado no evento
18. Uma queda nesse intervalo deixaria uma missão terminal com efeito pendente,
sem o formulário de conciliação que o Office mostra para `needs_input`.

Um teste novo reproduziu a falha no código anterior: o reconciliador promovia
a missão mesmo com o recibo `kanban_complete` pendente. Agora a conclusão
do caso de arquivo espera todos os recibos da missão saírem de `pending` ou
`unknown`. Após o `post_tool_call` confirmar `kanban_complete`, o mesmo
verificador independente relê o arquivo e pode concluir a missão.

Validação focada: o teste de recibo pendente passou; dois percursos com
dispatcher e worker reais passaram, incluindo a primeira gravação correta e
a correção de bytes antes de concluir. Ambos exigem que o evento de
assentamento de `kanban_complete` preceda o evento `completed`.

Uma repetição em perfil descartável com `qwen3.5:4b` local passou em 158,56 s:
dois turnos reais criaram missão e tarefa, o worker gravou `Total: 42.`, e
o verificador confirmou SHA-256
`21154c16a35102ec6a03aa90b86bbfe4fe0380b3ebaf21ad6bc09051f5b951b0`.
O recibo `kanban_complete` foi preparado no evento 13, confirmado no evento
16 e a missão passou a `completed` no evento 20. O destino foi relido fora
do verificador e teve o mesmo hash. [Recibo JSON](evidence/qwen-file-mission-settlement-2026-12-07.json),
SHA-256 `dc0d517fa616edfd5c88e12a1fc3b3053b617a766ee3304ac85f2c2606ef46c9`.
É uma única execução determinística; não mede outros critérios de conclusão,
efeitos fora da missão de arquivo ou confiabilidade longitudinal.
