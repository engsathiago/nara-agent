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
perfil indicado puder atendê-la. Para uma tarefa nova atribuída a outro perfil,
a chave de criação registra o perfil dono da missão. O plugin confere board,
chave, ID e assignee contra o cartão e a intenção gravada antes de admitir o
run ou preparar um recibo. A configuração e as credenciais continuam no perfil
executor; o código confiável do Mission Control acessa o banco da missão do
perfil dono somente para essa tarefa vinculada. Se o callback se perder, o
perfil dono recupera o status do cartão na manutenção do gateway.

Um gate com provedor de modelo controlado atravessou chat, dispatcher e worker
real em outro perfil: `write_file` e `kanban_complete` produziram recibos na
missão de origem, e um verificador independente conferiu o SHA-256 antes da
conclusão. Um piloto isolado com `gpt-oss:120b-cloud` também concluiu uma tarefa
de arquivo entre perfis após corrigir o juiz de objetivo, que exigia uma
chamada `kanban_complete` já concluída durante a sua própria decisão prévia.
O perfil executor não recebeu uma cópia da missão. Uma execução válida não
mede confiabilidade longitudinal, falhas entre hosts ou síntese livre de
resultados. Recibo: `research/NARA_KANBAN_PRECOMMIT_JUDGE_2026-12-07.md`.

O teste vertical usa um modelo controlado em dois turnos HTTP do gateway e
confirma a escolha de um perfil real, o cartão no Kanban e o vínculo na
projeção durável. O teste termina no vínculo da tarefa.
