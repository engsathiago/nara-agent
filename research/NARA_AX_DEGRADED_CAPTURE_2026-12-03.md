# AX degradado no aplicativo real — 03/12/2026

Uma repetição do gate TextEdit após o resultado positivo registrado em
`NARA_REAL_TEXTEDIT_GATE_2026-12-03.md` encontrou a mesma janela própria,
mas o `computer_use` recebeu uma captura 1346×878 com **zero** elementos AX.
Uma consulta direta ao driver 0.23.2 reportou `degraded: true`,
`degraded_reason: ax_window_unresolved` e zero elementos. O doctor confirmou
permissões de Acessibilidade e Gravação de Tela, mas apontou desencontro entre
o executável fixado 0.21.0 e o serviço 0.23.2. Usar explicitamente o binário
0.23.2 e ativar o TextEdit não restabeleceram o gate. As tentativas foram
limitadas a arquivos temporários próprios; nenhum input foi enviado quando a
observação faltou e o TextEdit iniciado pela bancada foi encerrado.

O backend agora rejeita uma captura `mode=ax` sem elementos, mesmo se houver
pixels. A resposta é `capture_unavailable` e o alvo ativo é descartado. Uma
captura `vision` ou `som` ainda pode oferecer pixels, mas não equivale a um
índice AX válido. O teste de regressão cobre a combinação screenshot presente +
árvore AX vazia; nove testes direcionados passaram. Uma execução real com o
novo código terminou `blocked` e confirmou a limpeza do aplicativo.

O planejador experimental com Ollama local `qwen3.5:4b` não foi promovido. A
captura degradada bloqueou a chamada no gate real. Em duas chamadas isoladas
sobre observação sintética, o modelo devolveu JSON, mas primeiro representou
`keys` como lista e depois omitiu o `\n` final exigido no texto. O validador
recusou ambos antes de qualquer ação. Não há prova atual de planejamento por
LLM no TextEdit real nem de repetibilidade do gate determinístico; o sucesso
anterior permanece uma observação histórica específica.

Recibo local da última repetição: `/private/tmp/nara-real-textedit-ax-empty-20261203-h/result.json`.
Próximo teste depende de recuperar a árvore AX do driver em uma janela própria;
então repetir o gate determinístico antes de experimentar o planejamento.
