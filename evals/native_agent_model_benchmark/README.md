# Bancada de modelos em tarefa nativa

Esta bancada opt-in compara modelos locais do Ollama em uma tarefa pequena e
concreta: a Nara deve usar seu terminal para inspecionar um ZIP e gravar
`manifest.json`. Ela chama a CLI real da Nara por meio do oráculo ZIP existente;
não usa uma resposta JSON simulada como substituto da execução. Os três casos
congelados cobrem arquivos simples, caminhos aninhados com Unicode e múltiplas
pastas. Cada combinação de modelo, caso e repetição recebe um `NARA_HOME`
descartável e um limite de tempo igual.

No diretório raiz do projeto, com o Ollama local em execução e os modelos já
instalados:

```sh
scripts/nara-python -m evals.native_agent_model_benchmark.run \
  --model modelo-a:tag --model modelo-b:tag \
  --repeats 2 --output /caminho/para/novo-diretorio
```

`--output` deve apontar para um diretório ainda inexistente. Sem essa opção, a
bancada cria um diretório temporário e imprime seu caminho. Até cinco modelos,
três repetições e um `--case-timeout` de 120 a 240 segundos são aceitos. A
execução é sequencial; ela não tenta carregar vários modelos ao mesmo tempo.

`protocol.json` registra os casos, os digests informados pelo Ollama, a versão
do oráculo, a calibração, a revisão Git e o estado de alterações locais.
`summary.json` contém cada resultado, hashes SHA-256 dos arquivos de evidência
e agregados por modelo. As pastas de cada execução guardam o ZIP, o manifesto,
o recibo de uso, o traço de chamadas nativas, stdout/stderr e o perfil isolado.
O avaliador recalcula a nota a partir dos arquivos e exige correspondência
entre relatório, traço e recibo do processo. Uma tentativa que completou a
execução, mas não produziu o manifesto correto, recebe zero. Falta de recibo,
timeout e evidência inconsistente ficam sem nota. A métrica `native_score`
exige ao menos uma chamada real da ferramenta `terminal`.

Os resultados são apenas diagnósticos desta amostra. Não classificam modelos
estatisticamente, não promovem um modelo automaticamente, não medem aprendizado
contínuo e não validam segurança ou autonomia geral. A tarefa usa terminal
local e não contém isolamento de sistema operacional; execute apenas modelos
e código em que você confie, em máquina apropriada para testes.

Teste determinístico da própria bancada:

```sh
scripts/run_tests.sh tests/evals/native_agent_model_benchmark/test_run.py
```

## Importar falhas auditadas como lacunas de competência

Após uma execução, importe somente os casos **com nota auditada** e
`native_score` abaixo de 1. A importação é offline e explícita:

```sh
scripts/nara-python -m evals.native_agent_model_benchmark.import_gaps \
  --benchmark /caminho/para/resultado-da-bancada
```

O importador confere `protocol.json`, `summary.json`, cada solicitação e os
arquivos de evidência pelo mesmo `audit_case` da bancada. Tentativas sem nota
(timeout, recibo ausente ou evidência inconsistente) não viram falhas medidas.
Ele cria `competence-profile/` **dentro da pasta da bancada**, com uma lacuna
aberta por par caso/modelo e um artefato ZIP contendo os recibos e arquivos
auditados. Repetir o comando não duplica lacunas. O perfil normal `~/.nara` não
é alterado, nenhuma observação de competência é criada e nenhuma skill é
ativada.

Para consumir essas lacunas em segundo plano, use esse perfil isolado como
`NARA_HOME` numa instalação de teste e configure explicitamente
`<NARA_HOME>/config.yaml` com `plugins.entries.mission_control.settings.study_background`:

```yaml
plugins:
  entries:
    mission_control:
      settings:
        study_background:
          enabled: true
          interval_seconds: 600
          protocols:
            native.zip_manifest:  # conteúdo integral de um protocolo de estudo validado
              objective: "..."
              domains: [docs.python.org]
              cases_file: /absolute/path/cases.json
              evaluator: /absolute/path/evaluator.py
              system_file: /absolute/path/system.json
              development_case_ids: [practice-case]
```

Sem a chave `native.zip_manifest` e um protocolo completo, as lacunas ficam abertas e
nenhum estudo é iniciado. A promoção de uma skill continua sujeita aos gates
de estudo e avaliação reservada descritos em `docs/NARA_LEARNING_EVALUATION.md`.
