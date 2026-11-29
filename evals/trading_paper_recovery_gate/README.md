# Gate local de recuperação do Trading Lab paper

Este ensaio usa apenas o `TradingLab` local, SQLite e duas cotações **sintéticas**
congeladas em `synthetic-prices.csv`. Não há feed de mercado, credencial, API de
corretora nem adapter live. Ele testa a confiabilidade do ledger; não mede
estratégia, lucro ou desempenho em período futuro.

O runner cria um laboratório paper com saldo inicial de 1.000 unidades, grava
missão e recibo pendente e executa um worker em processo separado. Há dois
pontos de queda:

1. `after`: o worker grava o fill paper e sai antes de confirmar o recibo.
   O coordenador pausa o laboratório, reinicia os serviços e repete a mesma
   chave. O fill confirmado é lido sem nova ordem; saldo, posição e recibo são
   reconciliados.
2. `before`: o worker sai antes de gravar o fill. O coordenador reinicia e
   executa a intenção pendente pela mesma chave, criando exatamente uma ordem.

Cada missão é retomada duas vezes; a segunda não muda contagem de ordens nem
Event Log. O verificador lê o ledger SQLite de forma independente, compara
quantidade e saldo com notional e taxa, armazena artefato por hash e conclui a
missão. A operação paper usa transação SQLite imediata para chave, controles,
saldo, posição e fill; uma chave repetida com payload diferente é rejeitada.

Na raiz do repositório:

```sh
scripts/nara-python -m evals.trading_paper_recovery_gate.run_gate \
  --root /private/tmp/nara-paper-recovery-run
```

`--root` deve ser novo. A prova real de 29/11/2026 está em
`/private/tmp/nara-paper-recovery-live-20261129/result.json`. O dataset tem
SHA-256 `cbce2fa23f9717b51834c19f333bea990161fc7cbf03c6f1784713ae12c16c54`.
Após as duas quedas houve duas ordens, dois recibos confirmados, posição de
2 BTC fictícios, saldo de 799,6999 e nenhum evento/ordem extra na retomada.

Um período paper futuro com cotações adquiridas em tempo real, relógio/agenda,
limites de perda e avaliação pré-registrada permanece como gate A2 separado.
