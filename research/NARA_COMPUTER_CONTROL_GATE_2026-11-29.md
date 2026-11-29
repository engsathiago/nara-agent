# Terminal e browser no runtime Nara — 29/11/2026

Uma missão em perfil isolado usou `model_tools.handle_function_call` para
chamar o `terminal` e `browser_exec` reais da Nara. O terminal calculou o
SHA-256 de uma página própria. O navegador local abriu a página em loopback,
clicou no formulário e retornou `nara-owned-commit:1`. Fora do navegador, o
verificador leu o contador HTTP e encontrou exatamente um POST. O gate encerrou
a sessão/daemon do navegador que controlava e fez uma nova chamada que leu o
contador como 1 sem reenviar o formulário.

Mission Store e Receipt Store registraram a intenção antes de executar, dois
recibos confirmados, artefato com as respostas, verificação independente e
missão `completed`. O Event Log encerrou com 11 eventos. O arquivo próprio
permanece com SHA-256
`7d2128d7155a0ac0f68157f70023ae9feb5fdd49d1a4347e5ab25a490e4001e3`.
Prova bruta local: `/private/tmp/nara-computer-control-live-20261129c/`;
resumo público sem caminhos de perfil: `research/evidence/NARA_COMPUTER_CONTROL_GATE_2026-11-29.json`.

Os dois testes focados passaram; no caso negativo, `browser_exec` afirma sucesso
sem executar o POST e a missão termina `failed`, sem verificação positiva.
`health,ruff` também passaram. O teste é parcial: não demonstra mouse global,
modelagem por LLM, uso de sites externos ou recuperação após queda do processo
principal. A prova da sessão de browser reiniciada é observacional; ela não
mede identidade/PID do processo do browser antes e depois.
