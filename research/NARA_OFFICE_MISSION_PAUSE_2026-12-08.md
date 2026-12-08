# Pausa de missão no Nara Office

O Office Desktop e a página Office no navegador agora enviam `pause` pelo
endpoint versionado de ações da missão. `MissionStatus.PAUSED` é persistido no
Mission Store e pode voltar a `RUNNING` por `resume`, ou terminar por `cancel`.
O estado aparece no cartão; o botão diz “Pausar novas ações” para não prometer
interrupção instantânea de uma chamada externa já iniciada.

Ao pausar, a projeção revoga as concessões de runs Kanban. A admissão do
dispatcher, de novos runs, de reservas contratadas e de novos recibos de
efeito do worker exige estado ativo e recusa a missão pausada. Recibos já
iniciados continuam disponíveis para liquidação e conciliação; se algum
efeito estiver pendente ou desconhecido, o Office impede a retomada até que
seja conferido. Um pedido de continuação do modelo recebe `paused`, sem
reabrir a missão por conta própria. A reatribuição de tarefa ainda não
reivindicada e a parada de um run local identificado continuam disponíveis
enquanto a missão está pausada.

Estudos de fontes, study jobs e benchmarks de modelos ainda não têm checkpoint
de pausa e retomada para cada chamada. A API recusa `pause` nesses contratos,
e o Office não mostra o botão para eles. Isso impede que a interface prometa
parar um estudo que continuaria executando chamadas externas.

Verificação focada: `test_office_actions.py` atravessou a API real com versão,
replay e retomada; `test_run_admission.py` verificou revogação e bloqueio de
nova admissão; `page.test.tsx` exerceu os botões Desktop e a mesma porta REST.
Essas provas não cobrem uma ação externa em curso nem a instalação do Desktop,
que ficou para a etapa de teste online solicitada pelo usuário.
