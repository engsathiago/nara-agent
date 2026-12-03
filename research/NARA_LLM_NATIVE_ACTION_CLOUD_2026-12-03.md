# Ações nativas planejadas pela Nara Cloud — 03/12/2026

O gate rodou no Mac após congelar o código do planejador no commit
`bb7f3a1ce4`. O `AIAgent` da Nara solicitou `glm-5.3-flash:cloud` pela rota
`ollama-cloud` e recebeu um plano em **uma** chamada. O servidor não atestou
qual modelo foi efetivamente servido; o custo ficou `unknown`.

O plano continha, nesta ordem, clique na coordenada do campo da janela AppKit
própria, digitação de `nara-mouse-fixture-OK` e clique no botão Record por
índice AX. `validate_owned_plan` conferiu coordenada, texto, botão e ordem
antes de qualquer input. O `computer_use` de produção executou as ações;
uma nova captura AX confirmou o texto. O driver marcou o clique final como
`unverifiable`, mas o arquivo escrito pelo aplicativo próprio confirmou o
run ID e o texto exatos fora do driver.

A missão isolada terminou `completed` com 11 eventos. Os dois receipts ficaram
`confirmed/pass` e a verificação independente ficou `pass`. O processo da
janela própria foi encerrado. A varredura dos 2.064 arquivos do perfil de
teste não encontrou a credencial Ollama; o caminho do arquivo autorizado foi
fornecido apenas ao subprocesso e o valor não entrou no prompt, recibo ou
repositório. [Recibo compacto e hashes](evidence/NARA_LLM_NATIVE_ACTION_CLOUD_2026-12-03.json).

Antes disso, o mesmo gate local v2 bloqueou dois planos de modelos menores:
`qwen3.5:4b` e `llama3.2:3b` tentaram digitar antes de focar o campo. Nenhum
input foi enviado nessas tentativas. A prova cloud acrescenta um percurso
positivo com plano do modelo, execução e confirmação; ela não prova controle
de aplicativos arbitrários, operação sem supervisão, estabilidade em muitas
tentativas ou qualidade do modelo local. Os testes focados passaram 5/5 e
`scripts/check --staged` passou 16/16 antes da publicação.
