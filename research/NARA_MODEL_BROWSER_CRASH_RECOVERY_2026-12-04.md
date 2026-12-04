# Nara: POST do LLM, queda do processo e reconciliação, 04/12/2026

O runner `evals/mission_continuity/run_model_browser_crash.py` deu ao
`AIAgent` uma página própria em `127.0.0.1`. O modelo solicitado foi
`glm-5.3-flash:cloud`; o servidor de inferência não atestou o modelo servido.
O modelo escolheu `browser_exec`. A falha foi injetada no dispatch real após
o browser retornar o resultado `nara-owned-commit:1`, antes de
`post_tool_call` assentar o recibo. O processo do modelo recebeu `SIGKILL`.

Um intérprete novo abriu o mesmo Mission Store temporário, reconstruiu o Event
Log e encontrou o recibo de `browser_exec` pendente. O supervisor moveu a
missão de `running` para `needs_input`. O processo novo leu `/state` com
`browser_exec`; o servidor confirmou independentemente um POST antes e depois
dessa leitura. O recibo original foi assentado como `confirmed`, um artefato
de observação foi armazenado por conteúdo, e a missão chegou a `completed`.

Resultado real: `/private/tmp/nara-model-browser-crash-gate-20261204f/result.json`.
O resultado registrou PIDs distintos para a execução e a recuperação, 19
eventos, um único POST e status final `completed`. O arquivo de credenciais
Ollama Cloud foi lido somente em memória do processo do modelo.

Os testes de regressão cobrem três casos: POST e leitura confirmados; ausência
de POST; POST observado pelo servidor mas browser de recuperação indisponível.
Nos dois últimos, o recibo não é promovido sem a observação necessária.

O ensaio usa uma página controlada com endpoint de estado. O runner conduz a
reconciliação específica desse destino. Ele não demonstra que a Nara consiga
descobrir sozinha como conferir um site arbitrário, continuar o turno do LLM
interrompido, recuperar todas as superfícies da missão ou sobreviver à morte
do gateway inteiro.
