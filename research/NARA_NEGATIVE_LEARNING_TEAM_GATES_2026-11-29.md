# Hipóteses locais descartadas — 29/11/2026

## Currículo ZIP com compilador estrutural

Um protótipo isolado manteve o validador ZIP congelado e compilou sementes fornecidas pelo modelo em famílias estruturais separadas. Treze testes focados passaram, mas o ciclo completo com `qwen3.5:4b` e documentação oficial do Python foi rejeitado nas três gerações: o modelo forneceu 3 casos de desenvolvimento, 2 de transferência e 3 de canário; o oráculo exige exatamente 1/1/1. O ciclo não avaliou transferência nem ativou skill. A hipótese e o patch experimental foram descartados. Recibo com hashes e feedback por tentativa: `research/evidence/NARA_ZIP_TOPOLOGY_V5_REJECTED_2026-11-29.json`.

## Idioma explícito na bancada de equipe

Um prompt experimental exigiu português do Brasil da líder e dos especialistas sem alterar o avaliador. Quatro testes focados passaram. No caso real de reposição, a líder direta e a equipe atingiram 2/3 critérios; ambas acertaram os cálculos e falharam na recomendação. A equipe respondeu em português, mas sugeriu 16–18 unidades sem justificar a folga sobre o déficit de 14. A equipe levou 154,663 s e 6.888 tokens; a execução direta, 21,931 s e 2.243 tokens. Sem ganho, o prompt não foi incorporado nem a Fase 5 promovida. Recibo compacto: `research/evidence/NARA_TEAM_LANGUAGE_NO_GAIN_2026-11-29.json`.
