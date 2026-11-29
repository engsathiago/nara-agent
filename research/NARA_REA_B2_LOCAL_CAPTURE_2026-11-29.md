# REA B2: incremento local de captura controlada — 29/11/2026

A bancada em `evals/rea_live_gate/` compilou uma fixture binária própria e
verificou que o `ReverseEngineeringLab` da Nara escolhe a rota nativa com o
SHA-256 do executável. O REA 6.7.0 executou `capture-process` com prazo de
5 segundos, limites de saída/processos e observação de arquivo. A saída
esperada `nara-fixture:38` foi capturada com exit 0, limpeza verificada,
sem truncamento e sem alteração do binário ou da fonte. O REA reabriu a própria
Evidence e comparou terminal, interação, saída e sistema de arquivos como
`unchanged`.

A prova resumida está em
`research/evidence/NARA_REA_B2_LOCAL_2026-11-29.json`; os arquivos brutos
ficam em `/private/tmp/nara-rea-b2-gate-unsandboxed-20261129d/` nesta máquina.
O REA classificou a cobertura de processos como `unknown`: amostragem pode
perder processos curtos e a associação entre hash e imagem executada não é
atômica. O gate passou apenas para este incremento local controlado.

A primeira tentativa falhou ao compilar o helper Swift no cache em
`~/.cache/clang`; o runner agora define `REA_DARWIN_MODULE_CACHE_PATH` dentro
da saída isolada. Na sandbox de processos o helper ainda encontra `spawn EPERM`;
a execução local ampliada permitiu validar a fixture própria. O diagnóstico
também citou diferença entre build do SDK e do compilador Swift, que não foi
corrigida globalmente.

B2 completo continua pendente: sessão após interrupção, integração de capturas
no Event Log/Receipt Store, providers Android/JADX e firmware/Binwalk quando
houver caso consumidor. B3 de reconstrução independente não foi testado.
