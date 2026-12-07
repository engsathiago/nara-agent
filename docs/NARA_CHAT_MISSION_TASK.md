# Adicionar tarefa a uma missão pelo chat

Depois de iniciar a missão, peça à Nara uma tarefa com título e instrução
verificável. `nara_mission_task_add` usa a missão `running` vinculada
à sessão atual; o modelo não escolhe outro ID de missão. O runtime fornece o ID
da chamada para que uma repetição mantenha a mesma intenção e o mesmo ID de
tarefa. Dependências só podem apontar para tarefas já vinculadas à missão.

Quando o pedido indica um perfil executor, a ferramenta usa o perfil informado
se estiver elegível para o dispatcher local. Um nome inexistente é recusado
antes de registrar a intenção, e a resposta lista os perfis disponíveis.
Quando o pedido deixa a escolha com a Nara, a ferramenta
compara o título e a instrução com as descrições de função dos perfis existentes
e elegíveis para o dispatcher local. Se a correspondência for fraca ou ambígua,
usa `kanban.default_assignee` quando elegível, depois o perfil ativo quando
elegível. Sem uma dessas opções, a ferramenta recusa a criação.

A resposta informa o perfil escolhido e o motivo. A intenção persiste a mesma
decisão e, quando disponível, a identidade do modelo declarado na configuração
do perfil naquele momento. O Kanban continua resolvendo o modelo desse perfil
ao iniciar o worker. A escolha por descrição não mede qualidade de execução.

A ferramenta registra `mission.task_requested` antes de chamar `kanban_create`
e registra `mission.task_linked` com o ID canônico retornado. Se a resposta do
Kanban não for comprovada, informa `reconcile_required`, preservando a intenção
para uma repetição com a mesma chave. A repetição usa o perfil registrado no
pedido original, inclusive após alterações nas descrições ou configuração.
Uma tarefa vinculada só será executada quando o dispatcher estiver ativo e o
perfil indicado puder atendê-la. O perfil dono da missão agora reconcilia o
status do cartão pelo board, chave de criação e ID exatos, inclusive quando o
worker pertence a outro perfil e o callback local não alcança a missão. Esse
passo não transporta recibos nem concede admissão de execução entre perfis;
esses caminhos ainda precisam de implementação e prova vertical.
O teste dessa reconciliação conclui o cartão por um segundo processo CLI no
perfil executor e verifica que o hook de manutenção do perfil dono recupera o
status. Ele não executa o worker LLM entre perfis.

O teste vertical usa um modelo controlado em dois turnos HTTP do gateway e
confirma a escolha de um perfil real, o cartão no Kanban e o vínculo na
projeção durável. O teste termina no vínculo da tarefa.
