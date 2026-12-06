# Browser real em missão Kanban após queda do worker

Em 06/12, a fixture chat → Mission Control → Kanban → worker gerenciado
submeteu um formulário uma vez em uma página HTTP local controlada. O
`browser_exec` usou Chromium real. O processo do worker foi encerrado com
`SIGKILL` depois da resposta do browser e antes de assentar seu recibo.
O gateway reiniciado marcou a missão `needs_input`, preservando o efeito
pendente. Um processo observador leu `/state` pelo browser da Nara e conferiu
o contador independente do servidor antes de confirmar o recibo original.
O dispatcher marcou a primeira tentativa como `crashed`, abriu a segunda
tentativa no mesmo cartão e o novo worker leu o destino sem outro POST.
O verificador separado arquivou a observação por conteúdo e a missão terminou
`completed` com verificação `pass`.

O [recibo compacto](evidence/mission_worker_gate/browser_recovery_2026-12-06.json)
registra o mesmo cartão, runs 1 e 2, um envio independente, recibo reconciliado,
artefato e estado terminal. O teste focado passou com Chrome instalado fora
da raiz real `~/.nara`, preservando a proteção de I/O do runner; a regressão
de recuperação de arquivo também passou. `scripts/check` concluiu 16/16.

O modelo HTTP determinístico escolheu as ferramentas. O navegador, o gateway,
o Kanban, os processos, o destino HTTP e as ferramentas foram reais. O ensaio
cobre uma posição de queda e um destino controlado. Não prova decisão por LLM
real, reconciliação automática de sites arbitrários nem recuperação de outros
efeitos de browser. Sem observação independente, a missão permanece bloqueada
e o worker não reenvia o efeito.
