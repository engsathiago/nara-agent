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

Quando o usuário declarar um teto em dólares, `nara_mission_start` aceita
`budget_usd` opcional e o grava no contrato da missão. A mesma chamada repetida
precisa conservar o mesmo teto; um valor diferente é recusado. O orçamento
segue `mission_control.request_cost_contracts` no perfil do worker: sem rota
contratada, o cartão fica em `budget_unavailable`. O teto contabiliza as
requisições da líder vinculada e dos workers admitidos, inclusive o julgador
de metas contratado. Quando o pedido traz teto explícito e ID de entrada
durável, a primeira inferência da líder também é reservada antes da criação
mediada pelo modelo. Chamadas anteriores sem esse vínculo e o HTTP arbitrário
de ferramentas ainda ficam fora desse ledger. Assim, `budget_usd`
não é garantia de custo total da conversa.

Criar uma missão não cria automaticamente tarefas, não executa a solicitação
nem comprova conclusão. Conclusão exige os receipts e verificações do Mission
Control. Em uma entrada com ID estável e acesso ao Mission Control, a forma
direta “Crie/Inicie/Comece uma missão para X. O critério é que Y.” admite a
missão antes de o modelo responder. O runtime fornece X e Y à mesma ferramenta,
que grava o escopo e vincula o goal à sessão. O resultado segue para o modelo
com o ID da missão e o estado registrado. Reprocessar a mesma entrada recupera
a mesma missão, inclusive após um estado terminal.

Pedidos sem critério explícito ou com instruções adicionais passam pelo modelo.
Para a frase isolada “Crie uma missão para preparar um relatório verificável”,
a ferramenta conserva o objetivo e pede evidência verificável da conclusão.
Com um modelo controlado, o teste da conversa comprovou a admissão antes da
resposta e a repetição após cancelamento. Um ensaio pelo gateway local repetiu
o mesmo `input_id` em `prompt.submit` e observou uma admissão, uma chamada
de resposta ao modelo e uma missão com quatro eventos. Em ensaio posterior,
`qwen3.5:4b` local respondeu ao primeiro pedido em 33,3 s com uma chamada,
com a missão já gravada. O avaliador auxiliar segurou o recibo; essa limitação
e o gate corretivo estão em
`research/NARA_LOCAL_GOAL_JUDGE_LATENCY_2026-12-04.md`. A execução das tarefas
exige validação própria.

## Adicionar uma tarefa de relatório

Se a sessão tiver uma missão em execução, o pedido abaixo em uma linha, com
caminho absoluto e conteúdo literal entre aspas, pode criar o cartão antes
da primeira chamada ao modelo.

> Adicione uma tarefa à missão para gravar o relatório em "/caminho/relatorio.md". O conteúdo deve ser exatamente "Total: 42.".

O pedido precisa trazer um ID de entrada persistente e a sessão precisa ter
acesso ao Mission Control. A seleção de perfil segue as regras do Kanban.
Repetir o mesmo ID de entrada recupera o cartão enquanto a missão está em
execução. Pedidos sem as aspas do exemplo, com aspas dentro do conteúdo, com
várias linhas ou com instruções adicionais seguem pelo modelo. O Kanban
enfileira o cartão para o worker gravar o arquivo.

## Concluir uma missão com critério de arquivo

Para uma missão com um único cartão, declare o caminho absoluto e o SHA-256
esperado no pedido original. Use o formato abaixo e substitua os dois valores
pelos dados do arquivo esperado.

> Crie uma missão para preparar o relatório. O critério é que o arquivo
> "/caminho/relatorio.md" tenha SHA-256 <64 dígitos hexadecimais>.

Envie o pedido em uma linha e adicione a tarefa à missão no chat. Para esse
contrato de um cartão, `kanban_complete` exige um recibo confirmado de
`write_file` com o hash esperado e relê o arquivo antes de fechar o cartão.
Se o arquivo estiver ausente, for um link simbólico ou tiver bytes diferentes,
o cartão permanece em execução e o worker recebe o hash esperado e o observado
para corrigir o arquivo e tentar de novo. Após o fechamento, o verificador
independente relê o destino. O Mission Control registra a confirmação e um
artefato JSON com o caminho, o hash e os IDs do cartão e do recibo. Ele registra
a observação, e o conteúdo do arquivo continua no destino. A missão só passa para
`completed` se o arquivo corresponder ao hash que o usuário forneceu.

Use um destino persistente. O Kanban pode remover o workspace temporário do
worker ao concluir o cartão. A verificação exige um caminho sem links
simbólicos. Arquivo ausente, bytes divergentes ou critérios em texto livre
mantêm a missão aberta para verificação. A checagem anterior ao fechamento e
a transição do cartão usam recursos distintos; por isso a segunda leitura
continua necessária. A proteção anterior ao fechamento cobre somente o
contrato explícito de um cartão.
