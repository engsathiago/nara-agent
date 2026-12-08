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

O painel só atribui comentários à conversa enquanto o run continua ativo.
Comentários comuns não têm ID de run, então depois do encerramento não há
prova suficiente para separar respostas tardias de um run seguinte. O texto
passa por redação de segredos antes do armazenamento e na leitura do Office.
O painel limita a 30 mensagens recentes e o envio a 2.000 caracteres.

Validação local focada: API autenticada, replay e conflito de chave, rejeição
de run encerrado, leitura de resposta do worker, cursor antes da primeira
consulta, não duplicação na consulta seguinte e interface Desktop. O bundle Web
passou em Chrome com a API simulada: abriu o painel, repetiu uma falha 503 com
a mesma chave de requisição e mostrou a nota e a resposta sem erros de página.
O teste da API real foi separado desse ensaio de interface. Instalação e
observação de entrega real pelo modelo ficam para o ambiente de
desenvolvimento combinado.
