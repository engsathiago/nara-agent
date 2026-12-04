# Equipe local com Qwen 27B e saída limitada — 04/12/2026

## Protocolo e execução

A bancada `structured-v3` conservou seu painel e avaliador congelados
(SHA-256 `ebd289a987f13c77f957e119a32f21292c7e3010b98104ef5657edcbaeedb48a`).
O executor da bancada tinha SHA-256
`1461642e9e6b45d043b540a0e693d6554681d142cd2342abee5b19c1291693dd`.
A comparação direta versus líder mais dois filhos usou o mesmo modelo local
`orcarouter/Qwen3.8-27B-Uncensored:q4_K_M` (digest
`6fac2f98fdf716f292de04c8554681b1e1f3a0d71445e374afebb3433911f705`),
o catálogo Legião real, perfis `NARA_HOME` descartáveis por caso e o Ollama
isolado em `127.0.0.1:11435`. Cada chamada principal teve teto de 384 tokens
e `think=false`; cada caso teve limite externo de 600 segundos. O servidor
isolado aceitou apenas um modelo carregado e uma inferência paralela. Esses
controles definem um cohort novo, que não é diretamente comparável às execuções
anteriores de `structured-v3` com outros modelos e limites.

| Caso | Direta | Equipe | Tempo direto / equipe | Tokens direto / equipe |
| --- | ---: | ---: | ---: | ---: |
| Cotação e margem | 3/3 | 3/3 | 119,282 / 442,809 s | 1.033 / 2.073 |
| Reposição | 1/3 | 3/3 | 117,189 / 272,978 s | 1.002 / 3.331 |

No caso de reposição, a resposta direta propôs compra de 71 unidades; o
avaliador congelado exige 55. A equipe acertou 55 e devolveu o objeto JSON de
ação válido. Os dois filhos terminaram em ambos os casos. O resolver escolheu
`precificacao` para um filho da cotação, mas nenhum especialista específico do
Legião para os filhos da reposição; portanto o ganho observado nesta tarefa
não pode ser atribuído ao catálogo. O custo monetário permaneceu desconhecido:
o Ollama não forneceu preço, e energia não foi medida.

O [recibo compacto](evidence/team_live/58532a4403c55e22705c9f718c7584171487f83e52a0b49ffc015c0be59cbb42.json)
preserva hash do relatório, dos dois braços por caso, notas, tempo, tokens,
modelo e controles. Os perfis e traços brutos ficaram em
`/private/tmp/nara-team-qwen27-bounded-20261204`. A primeira tentativa sem
teto de saída foi interrompida antes de produzir uma resposta direta
avaliável; não entra nas notas.

## Decisão

Não promover delegação geral. Em cotação, a equipe manteve qualidade e gastou
mais tempo e tokens. Em reposição, a qualidade melhorou em um único caso, com
aproximadamente 2,3 vezes mais tempo e 3,3 vezes mais tokens. A repetição em
casos reservados, o orçamento monetário e a comparação com modelos menores
continuam necessários para uma regra de roteamento confiável. O ensaio mostra
que a mesma infraestrutura consegue produzir ganho de qualidade em uma tarefa,
e também que delegar sem evidência de benefício desperdiça recursos em outra.
