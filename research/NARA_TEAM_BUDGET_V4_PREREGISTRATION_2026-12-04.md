# Nara direta e com dois filhos sob o mesmo orçamento

Painel reservado de seis tarefas, cada qual com três campos inteiros e um
avaliador exato. Campos ausentes, extras ou repetidos invalidam o objeto.
A nota por braço vai de 0 a 18. Resposta sem conclusão vale zero; a cobertura
de braços concluídos também é exibida. Publicar diferenças pareadas por caso,
acertos totais, pares completos, tempos e tokens. Se houver falhas de prazo
ou medição, a evidência de qualidade fica inconclusiva. Se a equipe acertar mais
campos com 12 braços válidos, a vantagem é descritiva e restrita ao painel.

| Arquivo | SHA-256 |
| --- | --- |
| panel.json | c5c4f3f8b9663c047fef2239388d4293108b0cbe3154feebef1ba72b8830c94a |
| oracle.json | bd93cb6ffe7864f3a4847a80bbb341554ac4b3ac3b9fb30325ee6f6eb63fe010 |
| grade.py | 5f5e925f6796e4255475fc4fed960fd196a513af613116f0e7a68a8c3c62c121 |

Mesma versão local de Qwen 4B na líder, direta e filhos, com digest verificado;
mesma solicitação e esquema de resposta da líder. A equipe usa a rota
`delegate_task` com duas subtarefas fixadas no painel, depois sintetiza com a
líder. O braço mede delegação prescrita; o roteamento autônomo fica fora
do desenho. Os dois braços operam em processos e perfis descartáveis. Rodar
cada par em sequência, alternando qual braço começa. Sem repetições.

Teto de 288 tokens de saída e 8.192 tokens somados de entrada e saída por
braço. A execução direta pode usar uma chamada; a equipe pode usar duas
chamadas de filhos e uma de síntese. O proxy reserva os tokens de saída
antes de encaminhar cada chamada, conserva até 64 tokens para cada chamada
posterior e devolve o saldo que o Ollama confirmar como não usado. Os filhos
disputam a primeira reserva pela ordem real de chegada ao proxy; essa ordem
consta do recibo. O consumo de entrada só chega no recibo do provedor.
Estouro do limite combinado invalida o braço e bloqueia novas chamadas.
Uma chamada em curso pode ultrapassar fisicamente esse limite antes da medição.

Solicitar `think=false`. Registrar uso Ollama de entrada e saída por chamada,
latência e status, além do ledger Nara. O custo monetário e a energia
permanecem desconhecidos. O prazo por braço é de 40 segundos desde antes da
criação do processo até sua saída. Guardar o uso parcial observado quando
uma chamada falhar ou não concluir, sem imputar o consumo ausente.
