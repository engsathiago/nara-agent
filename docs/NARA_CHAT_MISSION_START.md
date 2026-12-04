# Iniciar uma missão no chat

Peça à Nara para criar uma missão com objetivo e critérios de conclusão. Exemplo:

> Crie uma missão para preparar o relatório de vendas. O critério é que o
> arquivo final exista e os totais sejam conferidos com os dados de origem.

A ferramenta `nara_mission_start` recebe objetivo e critérios. O runtime
fornece os IDs da sessão e da chamada, além do texto original do turno. Uma repetição da mesma chamada recupera a
mesma missão; não cria outra. O tool vincula o goal existente da Nara, passa a
missão para `running` e devolve seu ID e versão. A missão aparece em `nara
mission show ID` e na Nara Office. Se a sessão já possui outra missão ativa,
o pedido é recusado com o ID existente. `nara_mission_resume` continua uma
missão existente pelo ID.

Criar uma missão não cria automaticamente tarefas, não executa a solicitação
nem comprova conclusão. Conclusão exige os receipts e verificações do Mission
Control. O modelo deve ler o resultado da ferramenta antes de afirmar que a
missão foi iniciada. Em pedidos diretos em português como “Crie uma missão para preparar um
relatório verificável”, a ferramenta registra o objetivo escrito pelo usuário.
Quando a frase vem sozinha, o critério mínimo exige evidência verificável da
conclusão do objetivo registrado. A forma “O critério é que …” em uma segunda frase também
preserva o texto fornecido. Pedidos em outros formatos continuam dependendo
da interpretação do modelo. O teste de regressão força uma ampliação indevida
com modelo controlado e confere o objetivo e o critério registrados.
