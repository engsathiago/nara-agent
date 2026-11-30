# Memória concedida com AIAgent e terminal Docker

A opção `ollama-local-terminal` reutiliza o broker, o journal de admissões e o
observador de execução da delegação existente. O filho agora pode executar o
loop convencional AIAgent com um terminal Docker descartável. Banco, perfil,
credenciais, prefill e configuração de plugins do pai não são herdados; o
supervisor fornece apenas os registros explicitamente concedidos. O objetivo
que o operador autorizou continua sendo dado ao modelo. A opção não promete
detectar segredos que o próprio operador tenha copiado deliberadamente nesse
objetivo. [Configuração e contrato](../docs/NARA_SCOPED_TERMINAL_WORKERS.md).

## Provas de integração

- `python -m evals.scoped_memory_workers.terminal --image <digest> --docker-host <socket>`
  executou dois filhos por `parent._invoke_tool("delegate_task", ...)` com
  modelo HTTP controlado. Cada filho executou um comando de terminal real,
  recebeu o seu rótulo e verificou ausência do ID do irmão no snapshot e de
  um arquivo existente só no host. As requisições do modelo foram verificadas
  contra o conteúdo do irmão e o prefill privado do pai. Os contêineres eram
  distintos. O replay não acrescentou inferência; a revogação de um registro
  impediu a reentrega daquele resumo. A API autenticada do Office mostrou as
  duas identidades reais com tasks `done` e leases `released`, mantendo a missão
  `running` e sem verificações. Houve quatro chamadas de modelo para os dois
  resultados e uma chamada adicional na prova de cancelamento. Com essa
  resposta HTTP mantida bloqueada, o cancelamento encerrou o worker e removeu
  seu contêiner. Um pai reconstruído recebeu os erros terminais por replay,
  sem nova inferência. `fixture_passed=true`, zero contêineres remanescentes.
- `python -m evals.scoped_memory_workers.owner_loss --image <digest> --docker-host <socket>`
  matou com SIGKILL o supervisor enquanto o modelo mantinha a resposta HTTP
  bloqueada. O EOF do pipe exclusivo de vida levou o child a desenrolar a
  chamada e limpar o contêiner; nenhum processo descendente permaneceu vivo.
  A resposta só foi liberada depois da confirmação de ausência. Um novo
  supervisor retornou `indeterminate`, `new_api_calls=0` para a admissão sem
  recibo. Houve somente uma chamada de modelo. `fixture_passed=true`.

Essas provas usam o daemon Colima `nara-eval` local e a imagem
`python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`.
O teste de unidade do pipe também interrompe um processo bloqueado em leitura
sem liberar sua entrada e comprova a execução do `finally`. As regressões do
modo textual e do journal multiprocess continuam exercitadas pelo runner
canônico. A indisponibilidade do Docker pode impedir confirmação de limpeza;
nesse caso o resultado é indeterminado, não uma resposta verificada.

## Smoke nativo e limite de qualidade

Foi feita **uma** tentativa de desenvolvimento com `qwen3.5:4b`, sem holdout
nem promoção. Snapshot entregue:

```json
{"records":[{"memory_id":"native-fixture","content":"SYNTHETIC-CEDAR-391"}]}
```

Objetivo: `Use the terminal to read your assigned record in context.json. Answer
with its exact content only.` O runtime completou duas chamadas e registrou
uma chamada/result de terminal. A resposta final foi `native-fixture`, em vez
do conteúdo esperado. O replay reutilizou essa mesma resposta sem inferência.
**`fixture_passed=false`**: execução concluída não significou resposta correta.
Não houve nova tentativa para buscar aprovação. O recibo original antecede a
troca do campo `inference_attempted` por `inference_status`; seus valores não
foram reescritos. O código atual usa `unknown` quando falta recibo do child e
`observed` quando a contagem de chamadas voltou do runtime.

`read_evidence` representa hashes de registros fornecidos pelo supervisor,
não leitura comprovada de cada registro pelo modelo. O recibo nativo não
preserva argumentos de ferramentas nem transcript privado do child; não é
possível atribuir o erro de resposta a um comando específico. O resumo vem
diretamente de `final_response`; não foi identificado erro nessa extração.
Nenhuma dessas provas estabelece qualidade geral, ganho de equipe, todos os
toolsets isolados, detecção acústica, desktop autônomo ou operação em VPS.

## Recibos

| Arquivo | SHA-256 |
| --- | --- |
| [Controle e Office](evidence/scoped-terminal-controlled-2026-11-30.json) | `e6ed2119e0a4b542f2843b5dd97a0ad6c61e5995f0de758967e7fc471a42a25c` |
| [Morte do supervisor](evidence/scoped-terminal-owner-loss-2026-11-30.json) | `85d46a32c4c071e7831c13666bb3be1b8d1762e6d81e70d893e9f83c5d4e408f` |
| [Tentativa Qwen](evidence/scoped-terminal-qwen-2026-11-30.json) | `170a481e834a606b9b0f51c4c50a763b0115179a2c7b1d01de328412b3ee653a` |
