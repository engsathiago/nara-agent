# AX indisponível em janela própria: comparação independente — 03/12/2026

Uma janela AppKit descartável foi compilada de
`evals/computer_use_ax_gate/fixture.swift` e iniciada em `/private/tmp/`.
O processo 64141 publicou `ready`; o Orca listou uma
janela visível, não minimizada, com título exato
`Nara CUA AppKit Fixture 20261129` e ID 21750. Nenhum clique ou digitação
foi enviado. O arquivo de efeito `clicked` não foi criado e o processo foi
encerrado, sem instância remanescente.

No mesmo PID/janela, `orca computer get-app-state --app pid:64141 --json`
retornou `permission_denied`: janela visível, mas nenhuma janela AX após
1,5 s de tentativas. Repetir uma vez com `--restore-window` produziu o mesmo
resultado. Orca informou permissões `accessibility` e `screenshots` como
`granted`; sua capacidade de observação de screenshots e frames estava
presente. Assim, a falha não ocorreu apenas no parser ou na seleção do
wrapper `computer_use` da Nara.

Uma captura somente de leitura pela rota real da Nara,
`model_tools.handle_function_call("computer_use", {"action": "capture",
"mode": "ax", "pid": 64141, "window_id": 21750}, ...)`, retornou
`capture_unavailable`; o cua-driver informou resultado MCP vazio e tentou
o transporte CLI. `nara computer-use doctor --json` identificou binário e
serviço 0.23.2 sem divergência, Accessibility/Screen Recording concedidos e
capacidade AX geral alcançável. Esse doctor não comprova que uma janela
específica é observável.

Uma sonda direta da API AX executada pelo shell respondeu
`AXIsProcessTrusted=false` e erro `-25211`; esse processo não possui a
identidade TCC do Orca nem do cua-driver, logo não serve como oráculo para a
permissão deles. O conjunto de observações é compatível com bloqueio de AX
para esse alvo ou estado de Space/serviço; não isola a causa no macOS e não
justifica marcar o Gate 5 como concluído. A próxima investigação deve usar
uma janela própria visível com observação AX recuperada antes de permitir
qualquer input e repetir então a prova de três superfícies.
