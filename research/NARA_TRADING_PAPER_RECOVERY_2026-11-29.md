# Trading Lab paper: queda e reconciliação local — 29/11/2026

A execução real de `evals/trading_paper_recovery_gate/` usou duas cotações
sintéticas congeladas, laboratório isolado e nenhum adapter de corretora. O
SHA-256 do CSV foi
`cbce2fa23f9717b51834c19f333bea990161fc7cbf03c6f1784713ae12c16c54`.
O ledger paper da Nara gravou missões e recibos pendentes antes de duas quedas
controladas de worker, uma após o commit SQLite e outra antes dele.

Na queda após o commit, a retomada com o laboratório pausado encontrou a ordem
pela mesma chave e não criou outra. Na queda anterior ao commit, a retomada
criou exatamente uma ordem. Em ambas, um verificador independente comparou
ordens, posição e saldo com notional e taxa; os recibos foram confirmados e as
missões concluídas. A segunda retomada manteve nove eventos por missão e
nenhuma ordem adicional. O ledger final tinha duas ordens, posição 2 e saldo
799,6999 a partir de 1.000. Os detalhes públicos sem caminhos locais estão em
`research/evidence/NARA_TRADING_PAPER_RECOVERY_2026-11-29.json`.

Um teste novo falhou no código anterior porque a pausa bloqueava até a leitura
de uma ordem já confirmada. O reparo moveu a consulta idempotente para dentro
da transação imediata, antes do controle de pausa, e serializou leitura de
saldo/posição com a escrita. Uma chave reaproveitada com payload diferente é
rejeitada. O teste de concorrência envia oito pedidos simultâneos com a mesma
chave e observa um fill.

Este ensaio comprova recuperação local e ausência de duplicata para uma
simulação paper. Não comprova operação contínua em período futuro, qualidade
da estratégia, dados reais, integração de corretora ou modo live.
