# REA B3: reconstrução limitada da fixture própria — 29/11/2026

A trilha em `evals/rea_reconstruction_gate/` congelou cinco casos de interface
CLI antes da implementação da reconstrução (SHA-256 dos casos:
`53e1b74fb167faf80d85f962853c7f132406bcb79b1453ea0f53eba11a32cad5`).
O binário original passou esses casos antes de existir a solução. A reconstrução
Python foi criada em diretório isolado, sem importar o código C original.

O gate exige o binário e os recibos reais da captura REA B2 ligados ao mesmo
hash e Evidence ID. Executa original e reconstrução com os mesmos argumentos,
diretórios e variáveis de ambiente. Na prova local, 5/5 casos de CLI foram
idênticos, os hashes dos artefatos permaneceram estáveis e 5/5 sondas da
interpretação estática `entrada * 7 + 3` passaram na reconstrução. A prova
resumida está em `research/evidence/NARA_REA_B3_RECONSTRUCTION_2026-11-29.json`;
a Evidence REA original permanece em `/private/tmp/nara-rea-b2-gate-unsandboxed-20261129d/`.

O programa original só executa a transformação com a constante interna 5.
Logo, a equivalência dinâmica para outras entradas **não** foi demonstrada;
as sondas adicionais testam a reconstrução contra uma interpretação estática.
Este resultado cobre apenas o comportamento CLI alcançável da fixture própria.
Não valida B3 geral para programas arbitrários, nem a recuperação pendente de B2.
