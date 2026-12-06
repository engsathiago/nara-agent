# Trading Lab pelo CLI

O plugin Mission Control registra `nara trading`. Ele usa o mesmo banco dos
comandos de conversa `nara_trading_init`, `nara_trading_backtest` e
`nara_trading_status`. Os laboratórios são locais ao perfil ativo da Nara.

```sh
nara trading status
nara trading init "Cripto Pesquisa" --asset BTC --asset ETH --benchmark BTC
nara trading backtest LAB_ID /caminho/para/prices.csv
nara trading status LAB_ID
```

O CSV precisa ter as colunas `timestamp,asset,close`, estar ordenado por data e
ativo, sem pares repetidos, com preço positivo e finito. O backtest exige dados
para todos os ativos do laboratório e pelo menos quatro observações por ativo
com as janelas padrão (curta 2, longa 3). A saída registra o hash do dataset,
configuração, taxas, slippage, benchmark e drawdown. Repetir a mesma execução
retorna o mesmo `run_id`.

Opções de execução: `--short-window`, `--long-window`, `--fee-bps` e
`--slippage-bps`. Para mudar o modo ou controlar ordens simuladas:

```sh
nara trading mode LAB_ID paper
nara trading controls LAB_ID --pause
nara trading controls LAB_ID --resume
nara trading controls LAB_ID --kill
```

`--resume` retira somente a pausa. O kill switch permanece ativo. Os modos
disponíveis são `research`, `backtest` e `paper`; `live` não está disponível e
nenhum desses comandos envia ordens reais. O CLI não inicia uma missão nem
substitui a conversa com a líder: é uma superfície direta para o mesmo estado
de domínio. Consulte `nara trading --help` para os argumentos completos.
