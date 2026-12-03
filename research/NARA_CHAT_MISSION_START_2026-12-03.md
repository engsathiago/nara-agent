# Missão iniciada no chat — 03/12/2026

O plugin ganhou `nara_mission_start`. `model_tools` agora entrega o ID imutável
da chamada ao handler genérico; o modelo só fornece objetivo e critérios. A
missão recebe ID determinístico da sessão/chamada, é criada no Mission Store,
vinculada ao goal e retomada pela lógica já usada por
`nara_mission_resume`. Repetir a chamada não duplica eventos. Uma segunda
missão ativa na sessão é recusada; uma disputa simultânea deixa apenas uma
missão `running` e cancela a criação perdedora. Um teste parte de
`mission.created` já persistido e conclui o vínculo após interrupção.

O gate `/private/tmp/nara-gateway-chat-start-20261203-a` usou resposta de
modelo controlada no chat HTTP real. Tool Search, Mission Store, goal, CLI e
dashboard concordaram em uma missão `running` e quatro eventos. No primeiro
ensaio com Ollama local `qwen3.5:4b`, o modelo chamou a ferramenta, mas
acrescentou ao objetivo dados de competência da Nara que o pedido vago não
especificava; o gate recusou a fidelidade do objetivo. O pedido seguinte
congelou objetivo e critério exatos antes da inferência. O modelo local
selecionou a ferramenta e ambos foram preservados; missão, goal, CLI e
dashboard concordaram. Uma repetição com o código final do relatório também
passou, com `model_selection_proven: true` e
`selection_guided_by_explicit_request: true`.

| Execução | Resultado | SHA-256 do `result.json` |
| --- | --- | --- |
| Modelo controlado a | `passed` | `51d61934abb6f2f6047dcc5e1434681a8b3190e020fd35c257cb5168c70ac2dd` |
| Ollama local a, pedido vago | `blocked`; objetivo ampliado indevidamente | `9a5a3656dfdb7bea464cfa6ab3a345cfca6312cfbebd55cd718b3da519da9b85` |
| Ollama local b, pedido explícito | `passed` | `5e4c55d42dfae423178de704aa13524ac62bfa9d3b6d8a2ac373d5e4db27b571` |
| Ollama local c, código de relatório final | `passed` | `c94f624d8cbd29734b1c7dcccb666103579a27c0b3e40baa0a1dfd0aee2108de` |

O gate não criou tarefas nem executou o relatório pedido. Não prova que o
modelo sempre escolherá essa ferramenta em pedidos vagos, nem que concluirá
missões autonomamente. O provedor local não atestou digest servido e o custo
permaneceu desconhecido.
