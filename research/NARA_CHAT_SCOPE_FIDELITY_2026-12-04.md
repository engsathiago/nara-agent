# Fidelidade do escopo de missão no chat — 04/12/2026

O runtime passou a entregar à ferramenta o texto canônico do turno do usuário,
sem o contexto transitório injetado para o modelo. Na forma direta em português
`Crie/Inicie/Comece uma missão para X`, o Mission Control usa o objetivo dessa
frase e o critério declarado na frase seguinte, quando presente. O resultado
da ferramenta devolve o escopo persistido. Uma resposta controlada que inventou
competências da Nara foi ignorada no teste vertical de `AIAgent` e Tool Search.

O pedido vago antes bloqueado, “Crie uma missão para preparar um relatório
verificável.”, passou no gateway HTTP com `qwen3.5:4b` local: objetivo correto,
um critério mínimo sem tema inventado, missão `running`, quatro eventos e
concordância entre Mission Store, goal, CLI e dashboard. O modelo fez duas
chamadas de ferramenta inválidas antes da chamada correta. Resultado:
`/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-chat-fidelity-local-2fbvcfcd/natural/result.json`.

O pedido com critério explícito preservou objetivo e critério no armazenamento,
goal, CLI e dashboard, mas o limite de 150 s interrompeu o ensaio antes da
resposta final do chat. Conferência:
`/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-chat-fidelity-local-2fbvcfcd/explicit/readback.json`.

O ensaio de modelo precedeu uma troca de redação do critério padrão; os testes
focados e o pre-commit passaram depois dela. A garantia determinística cobre
somente a forma direta indicada. Outros formatos dependem da interpretação do
modelo. Iniciar a missão não cria tarefas nem comprova conclusão.
