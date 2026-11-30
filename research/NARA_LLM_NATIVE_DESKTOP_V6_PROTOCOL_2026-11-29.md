# Gate v6 pré-registrado: captura AX estável depois da seleção

O v5 obteve JSON correto do `AIAgent` cloud, mas a captura AX fresca de Report
ficou vazia antes de qualquer input. A hipótese v6 é estreita: relistar as
janelas e repetir **somente leitura AX** até três vezes antes de mouse/teclado
recupera uma árvore transitória vazia, mantendo o alvo no PID e título exatos
da fixture Report. Ambiguidade, PID estranho, janela fora da tela ou ausência
de AXWindow, campo e botão após três tentativas bloqueiam input. A escolha do
modelo continua sendo apenas o `window_id` JSON; ele não recebe coordenadas
nem controle direto do desktop. O v5 não será repetido nem regraduado.

O modelo solicitado é `glm-5.3-flash:cloud` pela rota `ollama-cloud` do
`AIAgent` da Nara, com `NARA_HOME` temporário e chave fornecida por arquivo
local autorizado apenas ao subprocesso. O servidor não atesta o modelo
efetivamente servido. Uma única inferência é permitida, com prazo rígido de
90 segundos. Root novo: `/private/tmp/nara-llm-semantic-window-v6-glm53flash`.
Comando congelado:

`NARA_CLOUD_PROBE_ENV_FILE=/Users/fate/.athena/.env scripts/nara-python -m evals.native_mouse.semantic_window_cloud_v6 --root /private/tmp/nara-llm-semantic-window-v6-glm53flash`

Critério: resposta final deve ser só JSON com `window_id` inteiro do Report,
`completed=true`, uma API call; a captura pós-modelo deve vir de uma janela
única com PID/título próprios, AXWindow, campo e botão exatos; texto Report
confirmado por AX; marker Report com run ID e texto exatos; Draft sem texto
nem marker; Mission `completed`, dois Receipts `confirmed/pass` e Verification
independente `pass`. Qualquer falha mantém o gate negativo e não promove
controle arbitrário de aplicativos. A chave não entra em prompt, argv, recibo
nem artefato; custo e modelo servido podem permanecer desconhecidos.

O pré-teste **determinístico, sem LLM**, usou o mesmo `run_gate` e a nova
captura, escolheu Report por regra explícita e passou: Mission completed,
marker Report presente e Draft sem marker. SHA256 do `result.json`:
`306bf6e4e14606234c664a817a3096aa47fcafaaa62662b3a8cf628f614a4794`.
Testes focados 5/5 e `scripts/check` 16/16 passaram antes da inferência.

Hashes SHA-256 de código congelado:

- `semantic_window_cloud_v6.py`: `11a16d3849813af90419b1d64ce3d001229b389341c05a937281b5b3125ba4f5`
- `semantic_window_gate.py`: `1ad26470ade44173cfbfbc92ef6ce3499561585c7673563e26532a3891408e1b`
- `test_semantic_window_cloud_v6.py`: `62a959b9a746f9b1b8c0a85dfcbc24f0d383c5e8bce55a964e76ea519906312b`
