# Adicionar tarefa a uma missão pelo chat

Depois de iniciar a missão, peça à Nara uma tarefa com título, perfil executor
e instrução verificável. `nara_mission_task_add` usa a missão `running` vinculada
à sessão atual; o modelo não escolhe outro ID de missão. O runtime fornece o ID
da chamada para que uma repetição mantenha a mesma intenção e o mesmo ID de
tarefa. Dependências só podem apontar para tarefas já vinculadas à missão.
Um perfil executor inexistente é recusado antes de registrar a intenção; a
resposta lista os perfis disponíveis para uma nova tentativa.

A ferramenta registra `mission.task_requested` antes de chamar `kanban_create`
e registra `mission.task_linked` com o ID canônico retornado. Se a resposta do
Kanban não for comprovada, informa `reconcile_required`, preservando a intenção
para uma repetição com a mesma chave. Uma tarefa vinculada só será executada
quando o dispatcher estiver ativo e o perfil indicado puder atendê-la.

O teste vertical percorre dois turnos HTTP do gateway, Tool Search, criação da
missão, criação real da tarefa no Kanban e vínculo na projeção durável. Isso
prova o pedido e o vínculo, não a execução do worker nem a conclusão da missão.
