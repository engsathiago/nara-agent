# Precisão da recuperação por identificador — 03/12/2026

O ensaio anterior de transferência de memória acertou a resposta para a
pergunta sem evidência, mas recuperou dois fatos alheios a `Órbita-99` por
compartilharem palavras genéricas como `código` e `arquivo`. Um teste de
comportamento reproduziu os dois resultados indevidos no código anterior.

Quando a pergunta contém um identificador alfanumérico com hífen, a busca
agora exige que pelo menos um desses identificadores também apareça no fato.
O filtro ocorre antes dos rankings lexical e semântico. Consultas sem esse
formato continuam com o comportamento anterior. O teste cobre a consulta
positiva por `Lira-82` e a consulta negativa por `Órbita-99`, inclusive com
um embedder que daria similaridade máxima a todos os fatos.

`scripts/run_tests.sh tests/plugins/memory/test_nara_temporal.py
tests/plugins/memory/test_nara_temporal_process_continuity.py` passou 10/10.
O benchmark com `qwen3.5:4b` local, digest `7f3251fa6878`, foi repetido com
o mesmo protocolo congelado: 3/3 respostas positivas exatas com memória,
0/3 sem memória, 3/3 com procedência, 1/1 resposta `DESCONHECIDO` e zero
memórias recuperadas na pergunta negativa. Resultado integral:
`research/evidence/NARA_GATE4_RETRIEVAL_PRECISION_2026-12-03.json`.

Este ajuste cobre identificadores desse formato. Não mede precisão geral de
recuperação sem identificador, sinônimos, aliases ou menções a vários fatos.
A bancada continua fora do loop completo do `AIAgent` e do gateway.
