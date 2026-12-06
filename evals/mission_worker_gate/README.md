# Gate de missão com execução Kanban

O gate cria uma missão e uma tarefa por dois turnos de chat na sessão nativa
do gateway. Cada execução usa uma conta temporária e o perfil nomeado
`reporter`. O dispatcher canônico cria o processo que submete o claim ao
owner do perfil. O owner executa as ferramentas `write_file`, `read_file` e
`kanban_complete` em outro processo.

O relatório confere os identificadores dos processos, a tentativa Kanban e
o recibo terminal de admissão. O worker precisa produzir recibos de efeitos
confirmados e arquivar a leitura pelo Mission Control. Um verificador
independente compara a leitura arquivada com o conteúdo esperado, confere seu
SHA-256 contra o recibo e compara o anexo Kanban com os bytes esperados. A
missão passa para `completed` depois da verificação.

```sh
scripts/run_tests.sh tests/evals/mission_worker_gate/test_run.py
python -m pm.build_env --source . --out .venv --group dev --group test
.venv/bin/python -m evals.mission_worker_gate.run --output /tmp/nara-worker-gate
.venv/bin/python -m evals.mission_worker_gate.run --crash-recovery-output /tmp/nara-worker-crash-gate
.venv/bin/python -m evals.mission_worker_gate.run --mid-write-recovery-output /tmp/nara-worker-mid-write-gate
```

O segundo teste do mesmo arquivo encerra com `SIGKILL` o processo do gate e
seu gateway depois que o worker confirmou os três efeitos e antes da
verificação. Um novo intérprete reinicia o gateway no mesmo `NARA_HOME`
temporário, confere
uma única tentativa Kanban, três recibos e seus seis eventos de preparo e
assentamento, verifica o artefato e conclui a missão.

O terceiro teste para o worker gerenciado depois que `write_file` volta com
sucesso e antes que o hook assente o recibo. O gate confere o arquivo e o
recibo pendente, depois mata o worker, o subprocesso do dispatcher e o
gateway com `SIGKILL`. Após o reinício, a manutenção do gateway compara o
SHA-256 do destino com a intenção original. O dispatcher encerra a tentativa
interrompida e inicia outra para o mesmo card. O novo worker recebe o
resultado da recuperação, lê o arquivo e entrega o anexo. O gate confere
que o arquivo preservou a identidade até a entrega, que o diário registra
uma única escrita e que o verificador independente conclui a missão.
O ensaio usa uma cadência reduzida de manutenção para testar esse ponto de
queda de forma local e reproduzível.

Use um diretório de saída novo. `result.json` registra o resultado e as
identidades observadas. Os logs e os bancos isolados ficam na mesma saída.
O modelo HTTP determinístico de loopback controla as chamadas de ferramenta.
Este ensaio cobre o chat nativo e o worker no mesmo perfil, sem medir seleção
por LLM, colaboração entre perfis ou a interface Electron.
