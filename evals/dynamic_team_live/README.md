# Comparação real: Nara direta versus equipe

Bancada opt-in que chama o `AIAgent` real e a rota `delegate_task` com dois
especialistas em cada caso. Usa um perfil `NARA_HOME` descartável por caso,
consulta o catálogo Legião local e registra modelo, escolha de especialista,
resposta, nota, tempo e uso por sessão pai e filhos. Os casos são pequenos e
congelados; o resultado não promove automaticamente uma equipe ou modelo.
As instruções do especialista entram no `context` da tarefa pelo mesmo
`_bind_task` usado pelo dispatch nativo. Cada filho recebe também a solicitação original no contexto, com os dados fornecidos pelo usuário. O relatório identifica esta preparação em `worker_input`. O `goal` conserva apenas a tarefa.
Execuções anteriores que prefixavam as instruções no `goal` não são diretamente
comparáveis com esta preparação; o relatório identifica `specialist_binding`.

Na raiz do repositório, com Ollama e os modelos instalados:

```sh
scripts/nara-python -m evals.dynamic_team_live.run --live \
  --legiao-root /caminho/para/Legiao-Local \
  --output /caminho/para/diretorio-novo
```

Os padrões são `qwen3.5:4b` para a líder, `llama3.2:3b` para os filhos e
`http://127.0.0.1:11434` para o Ollama. `--model`, `--worker-model`, `--endpoint`
e `--case-timeout` permitem ajustes. O prazo externo por caso é 300 segundos
(aceita 120 a 900). Uma execução que excede o prazo ou não produz recibo
fica incompleta; os arquivos de stdout e stderr do worker permanecem no
diretório de saída.

`--max-output-tokens` aplica o mesmo teto (64 a 4096) às chamadas principais
da agente direta, líder e filhos. `--ollama-no-think` solicita `think=false`
nessas chamadas;
use somente quando o modelo instalado aceitar esse campo. Os dois controles
são opt-in, seguem para os processos filhos e aparecem em `report.json`. Eles
definem um novo cohort: não compare suas notas ou latências com execuções que
usaram outros limites como se fossem o mesmo experimento.

`report.json` traz a comparação e cada caso guarda `direct.json`, `team.json`,
`outcome.json` e um perfil isolado. `verified_team` confirma apenas que a rota
real de delegação terminou, não que o especialista era apropriado nem que a
equipe superou a execução direta. A nota independente verifica os números e
um requisito textual por caso. Falhas de idioma, omissões e maior custo
permanecem visíveis.

Teste local da bancada:

```sh
scripts/run_tests.sh tests/evals/dynamic_team_live/test_run.py
```

Use `--receipt-dir /caminho/permanente` para guardar um recibo compacto
junto com cada execução, inclusive se houver timeout. Para arquivar uma
execução existente, sem chamar os modelos:

```sh
scripts/nara-python -m evals.dynamic_team_live.receipts \
  --output /caminho/da/execucao --receipt-dir /caminho/permanente
```

O nome do arquivo é o SHA-256 dos seus bytes. Ele preserva o hash do relatório
original, os hashes das respostas, a configuração registrada e o resultado por
critério de cada braço pontuado. Casos interrompidos preservam o motivo e a
impressão digital das respostas parciais disponíveis, com nota nula. Os perfis,
o texto das respostas e os logs permanecem no diretório da execução.

## Painel estruturado v3

O modo `--suite structured-v3` usa casos novos, um avaliador versionado por hash e
objetos JSON para ação de compra e cotação. Ele evita avaliar recomendações por
radicais de palavras e registra `suite_source_sha256` no relatório e recibo.
A opção padrão `legacy-v1` mantém exatamente os casos e notas anteriores.
Veja `research/NARA_TEAM_STRUCTURED_V3_PREREGISTRATION_2026-11-29.md`.
