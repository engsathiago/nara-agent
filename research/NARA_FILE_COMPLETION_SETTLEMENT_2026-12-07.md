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
assentamento de `kanban_complete` preceda o evento `completed`. Não houve nova
execução com LLM real após esta mudança, nem este gate cobre outros critérios
de conclusão ou efeitos fora da missão de arquivo.
