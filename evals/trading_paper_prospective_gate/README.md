# Paper trading: protocolo congelado e feed sintético

Esta bancada opt-in mede o **mecanismo** da trilha A2 em um replay com relógio
virtual. O `protocol.json` e o `synthetic_feed.csv` são fixos e versionáveis;
o protocolo contém SHA-256 do feed, horários UTC, estratégia, limites,
sequência de decisões esperada e a indicação explícita de que a fonte é
sintética. O runner verifica o hash e grava uma cópia selada do protocolo
**antes** de criar o laboratório e processar o primeiro tick. Feed alterado
bloqueia a execução antes de abrir uma conta paper.

Cada cotação é enviada isoladamente a um processo novo, sem o restante do
feed; o CSV completo não é importado no banco que o worker abre. A agenda 09:00–16:00 UTC rejeita ticks fora da sessão; o limite por
ordem rejeita uma compra simulada de 100; o tick seguinte a 80 abre uma única
posição paper. Reexecutar esse tick em outro processo não cria um segundo
fill. O auditor lê ordens, posição e saldo diretamente no ledger SQLite e
confere preço, slippage, taxa e caixa. Não há cliente de corretora, credencial
ou ordem real.

Na raiz do repositório:

```sh
scripts/nara-python -m evals.trading_paper_prospective_gate.run_gate \
  --output /private/tmp/nara-paper-prospectivo-ensaio
```

O diretório de saída deve ser novo. O ensaio de 29/11/2026 passou em
`/private/tmp/nara-paper-prospective-gate-20261129-c/result.json`: quatro
ticks, decisões `outside_session`, `risk_blocked`, `paper_filled`,
`outside_session`, uma única ordem após replay, posição fictícia de 1 e saldo
919,87996 de 1.000. O relatório registra `future_period_proven=false`.

Datas futuras escritas num CSV sintético **não são observações futuras**.
A2 continua pendente: configurar fonte de cotações real, congelar estratégia e
período antes do primeiro dado, executar sob relógio real pelo período inteiro,
registrar indisponibilidade do feed, custos e falhas, e comparar o desempenho
líquido com benchmark sem usar os dados do período para escolher a estratégia.
