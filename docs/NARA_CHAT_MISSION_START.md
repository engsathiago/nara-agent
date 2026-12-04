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

## Concluir uma missão com critério de arquivo

Para uma missão com um único cartão, declare o caminho absoluto e o SHA-256
esperado no pedido original. Use o formato abaixo e substitua os dois valores
pelos dados do arquivo esperado.

> Crie uma missão para preparar o relatório. O critério é que o arquivo
> "/caminho/relatorio.md" tenha SHA-256 <64 dígitos hexadecimais>.

Envie o pedido em uma linha e adicione a tarefa à missão no chat. Quando o
worker concluir o cartão após gravar o arquivo com `write_file`, o verificador
relê o destino. O Mission Control registra a confirmação e um artefato JSON
com o caminho, o hash e os IDs do cartão e do recibo. O artefato registra a
observação, e o conteúdo do arquivo continua no destino. A missão só passa para
`completed` se o arquivo corresponder ao hash que o usuário forneceu.

Use um destino persistente. O Kanban pode remover o workspace temporário do
worker ao concluir o cartão. A verificação exige um caminho sem links
simbólicos. Arquivo ausente, bytes divergentes ou critérios em texto livre
mantêm a missão aberta para verificação.
