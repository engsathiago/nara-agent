# Mensagens diretas para o worker no Nara Office

O Office Desktop e Web permitem escrever uma nota para um worker Kanban admitido e
ativo. A API autenticada valida missão, tarefa vinculada, lease, perfil, sessão
admitida e ID do run. O registro usa `task_comments`, que já alimenta a ponte
de comentários do worker. Uma chave de requisição impede duplicatas e permite
repetir a mesma solicitação depois de uma falha de rede. A resposta da API
significa **registrado na tarefa**; não afirma que o modelo leu ou executou a
nota. O worker pode responder com `kanban_comment`, e o Office mostra essa
resposta no mesmo painel.

O gateway congela o último comentário já incluído no contexto do worker em
uma transação de leitura. A primeira consulta da ponte começa desse ponto, de
modo que uma nota enviada entre a criação da sessão e a primeira consulta
também é entregue ao canal de steer. Políticas antigas sem esse ponto mantêm
o comportamento anterior. O ID fica fora do ambiente dos filhos delegados.

Respostas novas enviadas pelo `kanban_comment` registram o ID do run e do
comentário em um evento na mesma transação. O Office pode reabrir o histórico
desse run após o encerramento, sem incluir respostas de uma tentativa seguinte.
Respostas escritas por versões anteriores sem esse evento ainda aparecem no
run ativo, mas não são atribuídas ao histórico encerrado. O texto passa por
redação de segredos antes do armazenamento e na leitura do Office.
O painel limita a 30 mensagens recentes e o envio a 2.000 caracteres.

A ponte do worker agora só avança o cursor de uma nota do operador depois que
`agent.steer` a aceita. Uma recusa ou exceção mantém a nota para a próxima
consulta; um aceite impede repetição na mesma execução. O teste de regressão
reproduziu a perda anterior e confirmou a nova tentativa. Isso prova a entrega
ao canal de direcionamento, mas ainda não prova leitura ou execução pelo modelo.
Um evento do run agora registra esse aceite para cada nota do Office, após a
resposta positiva de `agent.steer` e somente enquanto o mesmo run está ativo.
Desktop e Web mostram “registrada” ou “aceita pelo agente” na conversa; runs
arquivados conservam o estado. Se a gravação do evento falhar depois do aceite,
o estado permanece conservadoramente “registrada”, sem repetir a instrução.
Se o Office repetir a mesma requisição após uma falha de rede, o recibo idempotente
agora consulta esse evento do run e retorna `accepted` quando ele já existe;
sem o evento, retorna `recorded`. Isso não acrescenta prova de leitura.

Validação local focada: API autenticada, replay e conflito de chave, rejeição
de run encerrado, leitura de resposta do worker, cursor antes da primeira
consulta, não duplicação na consulta seguinte e interface Desktop. O bundle Web
passou em Chrome com a API simulada: abriu o painel, repetiu uma falha 503 com
a mesma chave de requisição e mostrou a nota e a resposta sem erros de página.
O teste da API real foi separado desse ensaio de interface. Instalação e
observação de entrega real pelo modelo ficam para o ambiente de
desenvolvimento combinado.

Depois, o gate local de histórico reabriu o mesmo run após a tarefa voltar a
ser reivindicada, sem misturar o comentário da execução seguinte. O handler
real `kanban_comment` emitiu o vínculo do run. Desktop Vitest abriu uma
conversa arquivada sem oferecer novo envio; Chrome abriu o mesmo estado Web
em modo de leitura, sem erros de página.
