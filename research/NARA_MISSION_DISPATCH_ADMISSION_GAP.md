# Admissão de tarefas de missão após reinício

O gateway inicia o watcher do Kanban ao subir. O watcher respeita a pausa
global e o dispatcher aplica as cotas de concorrência, a pressão de memória,
os bloqueios do quadro e a reivindicação transacional. Essa execução abrange
os cartões prontos mesmo quando nenhuma conversa é reaberta.

## Comportamento reproduzido antes da checagem

O dispatcher seleciona e reivindica o cartão em `nara_cli/kanban_db_dispatch.py`.
O hook `kanban_task_claimed` roda depois do commit do cartão. Em
`nara_cli/kanban_db.py`, a chamada aos observadores absorve falhas e o dispatcher
continua até o lançamento. A concessão do Mission Control é uma projeção em
outro banco, por isso seu estado atual não autoriza nem impede esse lançamento.
O supervisor também registra `needs_input` em outro banco. A manutenção do
gateway e a entrega de cartões podem progredir independentemente.

Um teste de integração inicia um processo local do dispatcher, encerra-o com
`SIGKILL` após uma simulação de tick e executa dois ticks reais em novos
processos. A função de lançamento registra tentativas sem executar um modelo.
O teste exige que o cartão comum chegue uma única vez à fronteira de lançamento
e que o cartão de missão permaneça na fila nas três situações seguintes.

- Missão em `needs_input`.
- Missão cancelada.
- Missão em execução com recibo pendente de uma tentativa anterior.

A checagem anterior à reivindicação usa a chave de criação `mission:` do
cartão e exige uma decisão explícita do Mission Control. A decisão confere
o quadro, o vínculo, o estado da missão e os recibos pendentes ou incertos.
Sem resposta válida, inclusive com indisponibilidade do armazenamento, o
cartão permanece na fila. Cartões comuns seguem pelo dispatcher usual.
O teste também cobre vínculo ausente, falha de armazenamento e um cartão
de missão ativa elegível. Os cartões elegíveis chegam uma vez à fronteira
de lançamento em dois ticks de processos distintos.

## Contrato necessário para revogação e orçamento

- Identificar a missão e o perfil responsável por metadados persistidos na
  admissão do cartão. Um cartão com posse conhecida e vínculo pendente deve
  aguardar a reconciliação. A classificação de cartões comuns deve continuar
  disponível quando o armazenamento de missões estiver indisponível.
- Centralizar a decisão de admitir a execução em uma autoridade durável. A
  troca de estado da missão, o bloqueio por efeito pendente e a reserva de
  orçamento precisam compartilhar o mesmo controle de concorrência usado pela
  autorização. O SessionDB já reserva tetos monetários por requisição para
  rotas com contrato, mas essa reserva não é uma concessão transacional de
  admissão do run no Mission Store.
- Vincular a autorização ao perfil, quadro, cartão e ID exato da execução.
  Reutilizar a mesma chave na recuperação dessa tentativa e rejeitá-la quando
  for revogada ou pertencer a outra tentativa. A decisão precisa abranger a
  aquisição da reivindicação e continuar válida na ativação do worker, antes
  de consultar o modelo ou executar um efeito. Uma leitura feita antes do
  lançamento, sozinha, deixa uma janela para cancelamento, esgotamento de
  orçamento ou perda da concessão.
- Tratar indisponibilidade do armazenamento, efeito pendente, posse não
  confirmada e orçamento sem prova como adiamentos observáveis do cartão da
  missão. Testar reinício antes da reivindicação, entre a reivindicação e a
  ativação, e revogação concorrente, com uma única ativação autorizada.

A checagem antes da reivindicação continua sendo o primeiro filtro. O owner
agora repete a decisão do Mission Control depois de criar a sessão e antes de
registrar `owner_admitted` para a primeira ativação do run. Um teste muda a
missão para `cancelled` ou prepara um recibo enquanto a sessão é criada e
confirma que não há admissão, `resume` ou `submit`; os dois casos falham na
versão anterior à segunda checagem. O fluxo normal de owner permanece coberto
pelos testes de admissão finita.

Na ativação do worker, a Nara agora exige o marcador `owner_admitted` com o
`request_id` do quadro, cartão e run exatos, e repete a decisão do Mission
Control antes de carregar o modelo. O teste recusa marcador ausente,
cancelamento e recibo pendente sem gravar `worker_bound`; uma execução vertical
chat → missão → Kanban → worker → arquivo → verificação continuou passando.
Um lease ativo do mesmo assignee com outro ID de run também deixou de ser
tratado como replay da mesma concessão.

O Mission Store agora grava `mission.run_admitted` antes do primeiro
`owner_admitted`. A concessão é idempotente para o mesmo perfil, quadro,
cartão, run e claim, e o marcador do Kanban carrega sua identidade. O worker
exige esse marcador e valida a concessão projetada antes de montar o modelo.
Uma nova tentativa revoga a anterior; cancelamento, `needs_input` e saída do
cartão de `running` também a revogam na mesma transação do evento da missão.
Recibo pendente ou incerto impede novas concessões e invalida sua leitura
enquanto não for assentado. O claim bruto não entra na projeção: somente seu
SHA-256. Testes exercitam replay, reinício, troca de run, efeito pendente e
cancelamento concorrente; a execução vertical de arquivo e o worker com teto
monetário continuaram passando.

Antes de cada POST contratado do worker, o owner anexa o banco da missão à
transação do SessionDB, adquire sua trava de escrita e valida o grant atual no
snapshot preso nessa transação. O cancelamento espera a reserva terminar; após
cancelar, uma nova reserva é recusada. Um teste com servidor HTTP real e
cancelamento concorrente verificou a ordem e o total conservado.

Kanban, Mission Store e ledger de orçamento ainda estão em bancos diferentes.
Uma intenção de ferramenta do worker Kanban agora exige o run e o claim ativos
na mesma transação que grava seu recibo. Replay da intenção e nova intenção
após cancelamento são recusados; recibos já iniciados ainda podem ser assentados.
O ensaio de arquivo verificado passou com a nova exigência. Uma revogação após
a reserva ou após a intenção ainda pode competir com a chamada externa já
iniciada. Esses fences não unem Kanban, o POST e o efeito da ferramenta numa
transação única. O gate completo segue aberto.

## Evidência de consumo disponível

O Experience Ledger recebe o hook de resposta da requisição primária. Cada
identidade de requisição gera uma entrada por missão e sessão, mesmo quando
várias respostas chegam no mesmo turno. O ledger mantém o total de tokens de
entrada normalizado pelo runtime, incluindo cache, e registra custo desconhecido
quando o hook não fornece preço. Os registros históricos podem incluir entradas
por turno. Chamadas auxiliares e tentativas sem resposta observada exigem
evidência adicional para contabilizar o custo total.

A reserva monetária dos workers delegados usa tetos por requisição informados
explicitamente para rotas específicas e os persiste no SessionDB antes do
transporte. Os workers do Kanban ainda precisam de uma autorização vinculada à
reivindicação e validada pelo gateway do perfil que ativa a sessão. Uma reserva
por sessão só pode compor o orçamento da missão quando a autoridade da missão
debita esse limite antes da ativação.
