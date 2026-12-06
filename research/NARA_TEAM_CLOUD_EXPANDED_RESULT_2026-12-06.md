# Empate no piloto pareado com Gemma 4

A resposta direta e a equipe de dois especialistas acertaram 6 de 6 campos cada em dois pares válidos. Os quatro braços usaram `gemma4:31b` da Ollama Cloud e completaram dentro dos mesmos limites por braço, de 3.072 tokens de saída, 16.384 tokens de entrada mais saída e 90 segundos. As oito chamadas previstas foram medidas e terminaram com `stop`. O [pré-registro](NARA_TEAM_CLOUD_EXPANDED_PREREGISTRATION_2026-12-06.md) foi gravado no commit `906e3566b8` antes das chamadas do painel.

| Caso | Braço | Acertos | Tempo (s) | Entrada | Saída |
| --- | --- | ---: | ---: | ---: | ---: |
| Alocação de salas | Equipe | 3/3 | 5,034 | 5.335 | 1.074 |
| Alocação de salas | Direta | 3/3 | 3,310 | 1.625 | 443 |
| Conciliação de lotes | Direta | 3/3 | 2,771 | 1.548 | 240 |
| Conciliação de lotes | Equipe | 3/3 | 3,746 | 5.158 | 600 |
| Total | Direta | 6/6 | 6,081 | 3.173 | 683 |
| Total | Equipe | 6/6 | 8,780 | 10.493 | 1.674 |

O oráculo independente deu diferença zero em cada par. A equipe usou 12.167 tokens somados e a direta, 3.856. Os dois braços alcançaram o teto da nota nestas tarefas. Este painel pequeno mede a delegação prescrita nestas condições. O custo monetário e a energia permaneceram desconhecidos.

O [recibo compacto](evidence/team_live/dba29746eb199ed529995987691bde688d538b599ca100799c60ca9b5d3a248b.json) registra os hashes das evidências brutas, a medição das oito chamadas, a saída final e a nota exata. A varredura verificou 75 arquivos brutos e o recibo compacto sem encontrar os bytes da credencial. Os sete testes existentes de `tests/evals/dynamic_team_live` passaram.
