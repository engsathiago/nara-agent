# Iniciar uma missão no chat

Peça à Nara para criar uma missão com objetivo e critérios de conclusão. Exemplo:

> Crie uma missão para preparar o relatório de vendas. O critério é que o
> arquivo final exista e os totais sejam conferidos com os dados de origem.

O tool `nara_mission_start` recebe objetivo e critérios, mas a identidade da
sessão e da chamada vem do runtime. Uma repetição da mesma chamada recupera a
mesma missão; não cria outra. O tool vincula o goal existente da Nara, passa a
missão para `running` e devolve seu ID e versão. A missão aparece em `nara
mission show ID` e na Nara Office. Se a sessão já possui outra missão ativa,
o pedido é recusado com o ID existente. `nara_mission_resume` continua uma
missão existente pelo ID.

Criar uma missão não cria automaticamente tarefas, não executa a solicitação
nem comprova conclusão. Conclusão exige os receipts e verificações do Mission
Control. O modelo deve ler o resultado da ferramenta antes de afirmar que a
missão foi iniciada. O teste com Ollama local passou quando o usuário forneceu
objetivo e critério explícitos; um pedido vago produziu detalhes não pedidos.
