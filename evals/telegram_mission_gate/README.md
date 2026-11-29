# Retomada de missão pelo Telegram após reinício do gateway

Com o extra `telegram` do projeto instalado, use um diretório de saída novo.

```sh
scripts/nara-python -m evals.telegram_mission_gate.run --output /private/tmp/nara-telegram-proof
scripts/run_tests.sh tests/evals/telegram_mission_gate/test_run.py -q
```

O CLI cria uma missão no perfil temporário. Cada processo real de
`nara gateway run` recebe uma mensagem privada distinta, via polling HTTP do
adaptador Telegram, e envia a resposta de volta ao chat simulado. O modelo HTTP
controlado escolhe a ferramenta de retomada. Após cada desligamento o ensaio
confere as mensagens e os recibos da ferramenta no SQLite e consulta a missão
pelo CLI. Também compara a sessão, o horário original de criação do goal e o
histórico completo de eventos entre os processos.

Observado em 29/11/2026 em `ac217ce6781b` com python-telegram-bot 22.8:
dois processos atenderam dois turnos na sessão `20261129_193356_f6944ae4`.
Os dois recibos registraram a missão em execução e os mesmos quatro eventos.
Houve um vínculo de goal. O relatório local ficou em
`/private/tmp/nara-telegram-final-b-20261129/result.json`.
Os dois casos do teste de regressão passaram, incluindo a rejeição de um
recibo atribuído a outra sessão.

A evidência cobre a continuidade local com API de bot simulada, token fictício e
modelo controlado. Entrega pela infraestrutura pública do Telegram, redelivery
do mesmo update e escolha espontânea da ferramenta requerem ensaios próprios.
