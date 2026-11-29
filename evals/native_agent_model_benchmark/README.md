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
