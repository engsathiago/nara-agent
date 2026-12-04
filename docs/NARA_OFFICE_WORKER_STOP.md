# Parar uma execução ativa pelo Nara Office

O botão **Parar esta execução do agente** aparece somente quando a tarefa da
missão tem um run ativo, lease correspondente e processo local com identidade
verificável. A API autenticada confere missão, tarefa, board congelado, lease e
`run_id`. Um PID remoto, reciclado ou sem fingerprint confiável é recusado.

A parada grava primeiro o bloqueio da tarefa e o encerramento daquele run.
Assim, uma resposta atrasada do worker perde o fence. Depois o processo recebe
o sinal de término. A resposta `terminated=true` confirma a saída e cancela
o lease imediatamente. Com `terminated=false`, a tarefa continua bloqueada
para revisão; a interface não deve anunciar que o processo já parou.

O reaper do Kanban retenta a finalização de runs encerrados após sua janela de
graça. Quando ele confirma que o processo saiu, o próximo tick do dispatcher
cancela o lease da missão e grava `operator_stop_lease_reconciled` no board.
A gravação do lease antecede esse evento: se a aplicação cair entre elas, o
tick seguinte repete a operação idempotente. `nara gateway start` mantém o
dispatcher embutido ativo; `nara kanban dispatch` também executa um tick
manual. Um tick de simulação (`dry_run`) não reconcilia.

Para retomar o trabalho, inspecione a tarefa bloqueada e os eventos do run,
confirme que o processo saiu, ajuste o responsável se necessário e então
retome a tarefa pelo fluxo do Kanban. A parada do processo não desfaz ações
externas já confirmadas; recibos `unknown` precisam de conciliação própria.
Esta ação não move um worker em execução para outro host ou perfil.
