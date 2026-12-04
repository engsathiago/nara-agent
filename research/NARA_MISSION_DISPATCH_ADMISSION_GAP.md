# Admissão de tarefas de missão após reinício

O gateway inicia o watcher do Kanban ao subir. O watcher respeita a pausa
global e o dispatcher aplica as cotas de concorrência, a pressão de memória,
os bloqueios do quadro e a reivindicação transacional. Essa execução abrange
os cartões prontos mesmo quando nenhuma conversa é reaberta.

## Lacuna observada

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

A falha esperada se restringe ao lançamento indevido do cartão da missão.
Use a opção `--runxfail` do runner para observar as três violações diretamente.

## Contrato necessário

- Identificar a missão e o perfil responsável por metadados persistidos na
  admissão do cartão. Um cartão com posse conhecida e vínculo pendente deve
  aguardar a reconciliação. A classificação de cartões comuns deve continuar
  disponível quando o armazenamento de missões estiver indisponível.
- Centralizar a decisão de admitir a execução em uma autoridade durável. A
  troca de estado da missão, o bloqueio por efeito pendente e a reserva de
  orçamento precisam compartilhar o mesmo controle de concorrência usado pela
  autorização. Hoje, o campo `Mission.budget` é um objeto livre e a fila do
  Kanban aplica limites operacionais, sem reserva monetária da missão.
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

O teste documenta o comportamento atual. A regra de admissão ainda não está
ligada ao dispatcher.
