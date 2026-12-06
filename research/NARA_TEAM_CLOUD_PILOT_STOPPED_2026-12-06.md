# Piloto pareado com Gemma 4 interrompido

O piloto seguiu o [pré-registro](NARA_TEAM_CLOUD_PILOT_PREREGISTRATION_2026-12-06.md) do commit `43bc21fbbb`. A resposta direta acertou os três horários previstos pelo oráculo. Os dois especialistas chegaram ao limite individual de 384 tokens, ambos com `finish_reason=length`. O proxy mediu as duas chamadas aceitas e recusou seis tentativas adicionais dos trabalhadores usando o limite local de chamadas. A líder da equipe não chegou à síntese.

| Caso | Braço | Tempo (s) | Tokens de entrada | Tokens de saída | Acertos |
| --- | --- | ---: | ---: | ---: | --- |
| Horários de entrega | Direta | 6,128 | 1.631 | 285 | 3 de 3 |
| Horários de entrega | Equipe | 11,699 | 3.543 | 768 | Braço inválido |

Os tempos ficaram dentro de 90 segundos. O gasto da equipe ficou dentro do teto agregado e esgotou a cota individual de ambos os trabalhadores. Os HTTP 429 foram emitidos pelo proxy local ao negar chamadas adicionais. O pré-registro interrompeu o ensaio no primeiro braço inválido, antes das duas execuções sobre medidores. Como o painel tem zero pares válidos, a diferença de qualidade permanece indeterminada. A causa observada é esgotamento da cota individual com essa alocação. A distribuição da saída entre conteúdo visível e raciocínio não foi registrada nas chamadas dos filhos.

O [recibo compacto](evidence/team_live/c47da73c3506bd6b1727d66133df6c3118f6b3f367fc2206f5be9ebbb8c03093.json) contém os hashes dos recibos brutos, a medição por chamada e a nota válida da resposta direta. A varredura local verificou 40 arquivos brutos e o recibo compacto sem encontrar os bytes da credencial.
