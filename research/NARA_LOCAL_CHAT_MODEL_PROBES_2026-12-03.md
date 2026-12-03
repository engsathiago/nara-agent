# Ensaios locais de chat e modelos — 03/12/2026

Dois ensaios opt-in usaram perfis descartáveis e apenas Ollama local. Nenhum
resultado foi promovido ao perfil normal ou usado como ranking geral de modelos.

## Missão e tarefa com seleção real pelo modelo

`qwen3.5:4b` recebeu dois turnos HTTP no gateway: iniciar uma missão com
objetivo/critério exatos e adicionar a tarefa `Write report`, instrução
`Create report.md`, perfil `default`. O modelo chamou `nara_mission_start` e
`nara_mission_task_add` por Tool Search. A primeira chamada da segunda
ferramenta omitiu `assignee` e `body`, e o esquema recusou a invocação. O modelo
corrigiu na mesma conversa. Mission Store guardou um único objetivo e critério
exatos; Kanban registrou uma tarefa `ready`, vinculada à mesma sessão e missão.
O ensaio não iniciou o dispatcher nem executou o relatório.

Uma segunda execução pediu seleção automática do perfil após acrescentar uma
dica de contexto para tarefas de uma missão ativa. O turno de tarefa terminou,
atribuiu `default` e vinculou o ID canônico, mas duas chamadas inválidas foram
rejeitadas antes da terceira. O turno inicial criou missão com objetivo e
critérios **diferentes** dos textos marcados como exatos pelo usuário; portanto
o gate de fidelidade da missão bloqueia a conclusão geral desse ensaio. A dica
de tarefa melhora a rota observada neste caso, sem provar fidelidade ou sucesso
consistente do modelo. Recibo:
`/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-local-chat-task-probe-i5wz7ncb/result.json`
(SHA-256 `ede116e010c49d8c06ec464b33a80813d1f9c36a256cf5f6b6617cf9f539e46e`).

Após migrar o roteamento para a API pública de plugins, o mesmo ensaio local
registrou a tarefa com `assignee=default`, estado `ready` e ambos os turnos
HTTP `completed`. O modelo preservou as palavras do objetivo e do critério,
mas suprimiu os pontos finais pedidos como parte do texto exato. O gate de
fidelidade continua bloqueado. Recibo:
`/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-local-chat-task-probe-kvo7l2dr/result.json`
(SHA-256 `8455bb1962bd64af50ebe4d36075bab3cd3c27bc7088b437a2883860bd6ebd5d`).

Recibo local: `/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-local-chat-task-probe-e6t82ph6/result.json`
(SHA-256 `e94dc359bc9b990130e0f004eb92fd9dab8396e0e6222d997d05276c27a6bb93`).
O script exploratório anterior à inferência está em
`/private/tmp/nara-local-chat-task-probe.py` (SHA-256
`87dadf2ebb78b2e087d1154ba8a5aa3d4c676ae6df5953ab30918efbfbe5a30e`).

## Comparação estreita de modelos

`evals.model_comparison.run_local` comparou `qwen3.5:4b` e `llama3.2:3b`
sob o mesmo protocolo de três previsões de manifesto ZIP, 768 tokens de saída
e 120 segundos por chamada. O Qwen obteve 2/3, média 3,85 s; o Llama 1/3,
média 5,30 s. Não houve falhas de chamada nem preço aferido. Os digests locais
foram, respectivamente, `7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`
e `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72`.
Três casos de uma categoria não provam superioridade geral nem seleção ótima
para outra tarefa.

Recibo local: `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-live-model-comparison-4rrvp2bq/summary.json`
(SHA-256 `6a6ba293bd003ee106c7c427959f6b1bea42ea712a4eb3c74b64fa8a101445e4`).
Protocolo `comparison.json` SHA-256
`09b08139c69a375055f89fef76041e2e3f90cd19abf6d476d6f273aae31c1035`.
