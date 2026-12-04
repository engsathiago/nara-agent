# ZIP nativo v9 — resultado da execução

O painel e a hipótese foram congelados no commit `f0a36a9128`, antes da
geração da candidata. O desenvolvimento em dois perfis/contêineres distintos
deu nota 0/0 ao baseline: nomes e diretório corretos, mas soma de bytes 26 e
0, contra 17 esperados. A geração única com `qwen3.5:4b` produziu candidata
inativa em 37,985 s, com 3.246 tokens de entrada e 405 de saída. O recibo CLI
tem SHA-256 `becedbe55f3f12c549969d5974fc03f056455ec60181a172e06f76b75506957a`.

A primeira invocação de avaliação parou em 0,088 s, antes de executar um caso:
comparava tuplas de `candidate.to_dict()` diretamente com listas do JSON do
recibo. O resultado vazio foi preservado com SHA-256
`e9f2816cc2bbff42f1f71409ddaa7932201789b68ad08570c227b84927a7bb1a`.
O commit `0c6413b280` normalizou apenas essa comparação para JSON canônico.
Painel, fonte, oráculos, candidata, ordem e orçamento não mudaram.

Na primeira avaliação efetiva, a candidata marcou **1/1 na prática**: duas
entradas de mesmo nome e 13 bytes corretos. O baseline da transferência
reservada atingiu o timeout supervisionado do Docker após 64,968 s e ficou
sem nota. O protocolo encerrou antes da candidata na transferência e de ambos
os braços do canário. A avaliação levou 109,573 s; o resultado tem SHA-256
`7980448ac129c4dc684fdd7af9a3323d039e605f876f4f67896bff49b4808680`.
O erro do avaliador está retido por hash
`3090432d9bde94afe2040a3102fef24fb821c9f7a1430fd496787a3923516aa5`.

Os bytes da skill renderizada em memória tinham SHA-256
`7375d1e58a954240cdc0c213a22d821b5ffce7a2d831ddf702a83be4b086dcbd`;
nenhum arquivo de skill foi publicado e a candidata permanece inativa. Não
houve retry de caso pontuado. O Gate 7 continua aberto: a prática mostra uma
competência possível, mas a transferência e o canário não demonstraram ganho.
