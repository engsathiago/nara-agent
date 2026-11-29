# Ordem da síntese da equipe — ensaio rejeitado, 29/11/2026

Em checkout isolado baseado em `0c7858778789`, testei uma síntese alternativa: as respostas dos workers aparecem primeiro, marcadas como evidência possivelmente errada e limitadas a 1.200 caracteres cada; a solicitação original e o formato JSON vêm por último. O patch experimental tem SHA-256 `cf443b88dd5213454d309b73c85e9532a6282f4a54a9b525176808252bcd014a`. O avaliador e os dois casos congelados permaneceram iguais. Líder e workers usaram `qwen3.5:4b` local, digest `7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`, com catálogo Legião e perfis descartáveis. Os cinco testes focados passaram.

| Caso | Direto | Equipe | Tempo direto/equipe | Tokens direto/equipe |
| --- | ---: | ---: | ---: | ---: |
| Margem de oferta | 1/3 | 0/3 | 22,8 / 84,5 s | 2.196 / 8.051 |
| Reposição | 2/3 | 2/3 | 14,2 / 61,4 s | 1.655 / 4.914 |

Na margem, a execução direta errou a margem sobre venda, usando 56,25%, e inventou benefício premium; a equipe devolveu JSON inválido. Em reposição, ambas acertaram os números, mas o avaliador de palavras não reconheceu as recomendações acionáveis `Stock 14 units...` e `Encomendar 14+ unidades...`. Mantive as notas congeladas e preservei as respostas literais no recibo, sem reavaliar após ver os resultados.

O ensaio é negativo: agregado direto 3/6 critérios, equipe 2/6, com mais tempo e tokens nos dois casos. A mudança experimental de prompt não será promovida. O recibo compacto em `research/evidence/NARA_TEAM_PROMPT_ORDER_V2_2026-11-29.json` registra hashes dos braços, saídas e limite do avaliador. Os traços brutos ficam em `/private/tmp/nara-team-gain-v2-20261129` durante a sessão. A Fase 5 permanece sem promoção para essa combinação.
