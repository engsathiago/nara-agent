# ZIP v13 — canário novo para a candidata v12

Este protocolo foi fechado antes de qualquer inferência no caso v13. O v12
gerou a candidata `02cd8c3f25b089d323dc`; sua prática recebeu 1/1 e sua
transferência reservada mediu baseline 0/1 e candidata 1/1. O canário v12
ficou sem nota após esgotar o limite de chamadas Cloud, e não será reutilizado.
O resultado v12 tem SHA-256
`dca7191827da1e0624aad578258383f6699d6c2b7dd75329243a2c16aebf12d8`.

O [caso v13](../evals/generated_curriculum/zip_metadata_v13_canary.json) é
novo: nomes e bytes diferentes dos painéis anteriores, com dois nomes
duplicados, um diretório e Unicode. O arquivo do painel tem SHA-256
`9cf9152284ce41de527cbed068cb38d19d8beb1c2cf8db3ba486ff0249809dd7`;
o ZIP produzido tem SHA-256
`9fa00bb1834805a4edcf15ff121d451edbc8030af635c01f2bf3e339f4bf8063`.
O oráculo nativo conferiu o manifesto esperado antes do ensaio. A skill
materializada da candidata tem SHA-256
`ff93086e976107b37701203bffd2c67497ec6f07717f947a1cb6456290e03de5`.

O [runner](../evals/generated_curriculum/run_zip_v13_canary.py), SHA-256
`460901d1258b809232645fda596259c35e3469396f2e7a9c9d9c5a593afd5f23`,
executa baseline e candidata, nessa ordem, pelo mesmo avaliador Docker e rota
`gpt-oss:120b-cloud`. O avaliador congelado tem SHA-256
`e9faede5b285bb0df9860a202526ac785e730cc107560da6a501a920f0eff4ce`.
O modelo local que encaminha à Ollama Cloud tem digest
`ac7f7a1e778577c4418f6a25e46e0b45dced6746c75422d4b343aa1495a022ed`.
O congelamento do ensaio tem SHA-256
`6e1c754651d82e4604b4573cc13484a763bfd7017351440c5219869b3234a7d6`.

O medidor limita os dois braços juntos a 12 chamadas, 768 tokens de saída por
chamada, 400.000 bytes de pedidos, 120.000 tokens de entrada reportados e
300 segundos. Pedidos são reservados antes do envio. Uma resposta sem uso
mensurável ou um limite esgotado deixa o canário sem nota. O resultado só será
`preliminary_gain` se baseline=0 e candidata=1, com ambas as avaliações
pontuadas. Empate, regressão, falha de avaliador ou orçamento excedido não
promovem skill. O perfil é descartável e `evaluation_only`.
