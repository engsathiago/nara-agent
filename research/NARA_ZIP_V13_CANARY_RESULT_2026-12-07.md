# ZIP v13 — canário interrompido pelo backend Cloud

O [protocolo v13](NARA_ZIP_V13_CANARY_PREREGISTRATION_2026-12-07.md)
foi executado uma vez no perfil descartável, com o congelamento de SHA-256
`6e1c754651d82e4604b4573cc13484a763bfd7017351440c5219869b3234a7d6`.
O baseline do caso novo iniciou; a candidata não chegou a ser avaliada.

O medidor registrou quatro respostas válidas e uma chamada que recebeu HTTP
502 do upstream (`teaching backend unavailable`). Depois disso, duas
tentativas foram negadas localmente. O avaliador terminou com `process_exit` e
registrou o baseline como `unscored`. O recibo informa 11.224 tokens de
entrada e 925 de saída nas respostas medidas; o custo monetário segue
desconhecido. O medidor foi marcado inválido e o resultado geral ficou
`unscored`, sem promoção de skill.

O resultado local tem SHA-256
`d1a76799f9380ce34e2967e08f51ac84fadcbd1167776e9e133293bee9e2ecbb`;
o medidor, SHA-256
`ef76082bbf22b6c670420028396dd15f5071124485949c58d1b1d4910e8e8c29`.
A falha não demonstra nem refuta ganho no canário. Como o caso já foi
apresentado ao baseline, outro teste de generalização exigirá caso novo.
Repetir este caso para diagnosticar disponibilidade seria um teste de
infraestrutura, não um holdout novo de aprendizagem.
