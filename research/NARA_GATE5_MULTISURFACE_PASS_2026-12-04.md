# Gate 5 local: três superfícies em uma missão — 04/12/2026

A bancada opt-in `evals/computer_control_gate/run_multisurface.py` executou
`terminal` → `browser_exec` → `computer_use` pelo caminho real
`model_tools.handle_function_call`, com a mesma missão
`owned-multisurface-control-v1` e perfil Nara descartável.

Recibo final: `/private/tmp/nara-multisurface-live-20261204c/result.json`.
O status foi `passed`, a missão ficou `completed` e o Event Log teve 13 eventos.
Uma reconstrução independente do `missions.db` encontrou três recibos
`confirmed` com verificação `pass`, uma verificação final `pass` e um artefato.

| Superfície | Efeito observado fora da ferramenta |
| --- | --- |
| Terminal | SHA-256 do HTML próprio igual ao hash calculado pela bancada. |
| Navegador | Servidor loopback registrou exatamente um POST, inclusive após reiniciar a sessão do browser. |
| Desktop | Janela AppKit própria foi localizada por PID/título, o botão AX foi acionado e o handler do app gravou `clicked\n`. |

A Nara recapturou a mesma janela após o clique. O texto `CLICKED` não apareceu
na árvore AX do CuaDriver 0.23.2, assim como no gate AX isolado. A prova do
efeito é o marcador escrito pelo aplicativo após o botão ser acionado; o
resultado registra `ax_recapture_shows_state=false` sem esconder essa limitação.
A captura AX usada para escolher o botão não indicou `ok: true` no retorno
válido; a bancada de coordenadas foi corrigida para aceitar esse contrato.
Ela passou em `/private/tmp/nara-cua-coordinate-live-20261204e/result.json`,
com clique de fundo e marcador independente.

`observed.json` conserva apenas a janela e os elementos da fixture na parte
de desktop. Não guarda itens de menu ou títulos de outros aplicativos que o
driver também expôs na árvore original. Os processos da fixture e do browser
controlado pela Nara foram encerrados ao fim do ensaio.

O resultado prova a integração local determinística dessas três superfícies,
recibos e verificação. Não demonstra que um LLM planeja sozinho a sequência,
controle de aplicativos arbitrários, execução remota ou retomada da missão
principal após queda do processo. Esses itens do Gate 5 continuam abertos.
