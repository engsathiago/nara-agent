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

## Recuperação da janela em outro Space

Uma nova execução do gate original ficou bloqueada na descoberta da janela,
com encerramento confirmado. Em uma sonda restrita a outro documento próprio,
o WindowServer listou o documento no Space `1` enquanto o Space atual era
`965`. A janela estava fora da tela e o cua-driver 0.23.2 encontrou zero
janelas AX no processo. Seu retorno registrou `ax_window_unresolved`.
Após ativar o TextEdit próprio pelo identificador do aplicativo, o Space
atual passou a `1` e a mesma janela ficou visível. Nessa condição, o Orca
observou o texto da sonda e o cua-driver retornou 275 elementos AX, incluindo
o texto exato no `AXTextArea`.

A bancada agora ativa apenas o TextEdit iniciado por ela antes de procurar
a janela própria. Cada captura AX precisa identificar o mesmo título antes
de qualquer ação que dependa dela. A regressão simulada tentou clicar no
documento errado com o código anterior. Com a correção, a bancada interrompeu
o fluxo antes do clique. O conjunto direcionado passou em oito testes.

Duas execuções do gate determinístico com a correção terminaram com missão
`completed`, 11 eventos, ambos os recibos `confirmed` com verificação `pass`,
29 bytes salvos e encerramento confirmado do TextEdit. As duas usaram o
serviço local 0.23.2. O SHA-256 do arquivo salvo em ambas foi
`4d2335b2ee01b3542670b090bba9710268ad57414f66a94bcdb8b76a49899284`.

| Cliente | Recibo local | SHA-256 de `result.json` |
| --- | --- | --- |
| 0.23.2 instalado | `/private/tmp/nara-ax-reliability-activated-20261203-a/result.json` | `38ff45a5507cdd648ae9939647af79890f9630e2bf36b2c93a98d1bd09ea1cfe` |
| 0.21.0 fixado | `/private/tmp/nara-ax-reliability-activated-20261203-b/result.json` | `057d9f90bfe2717a646102acdd2b348a012dcd7b81dec5386d278cfdbd91155e` |

A reprodução isolou a falha com a janela fora do Space atual. A causa da
captura anterior com pixels e árvore vazia em uma janela listada permanece
em aberto. O backend continua recusando capturas AX vazias. As duas
execuções usaram ações determinísticas e o planejador LLM segue sem prova
neste aplicativo real.
