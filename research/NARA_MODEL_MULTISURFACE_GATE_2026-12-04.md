# Nara: missão LLM em terminal, browser e AppKit, 04/12/2026

## Prova

Runner: `evals/computer_control_gate/run_model_multisurface.py`.
O `AIAgent` recebeu `terminal`, `browser` e `computer_use`, uma página própria
em `127.0.0.1` e uma janela AppKit descartável. O runner vinculou o turno à
tarefa de uma única missão no Mission Control. O LLM planejou e chamou as
ferramentas; o verificador local exigiu o hash na saída terminal, um único POST
no servidor, captura AX, clique e o arquivo `clicked` escrito pelo próprio app.
O `computer_use` foi limitado ao PID, janela e botão da fixture. O modelo não
recebeu os itens globais de menu que o macOS acrescenta à captura AX.

| Execução | POSTs | Marcador AppKit | Recibos | Missão | Tempo do turno |
| --- | ---: | --- | --- | --- | ---: |
| `/private/tmp/nara-model-multisurface-gate-20261204c` | 1 | `clicked` | 8 confirmados | `completed` | 57,64 s |
| `/private/tmp/nara-model-multisurface-gate-20261204d` | 1 | `clicked` | 7 confirmados | `completed` | 42,09 s |

Na execução final, o modelo solicitou `glm-5.3-flash:cloud`, fez sete chamadas
à API e usou `terminal`, `browser_exec`, `computer_use`, `tool_search` e
`tool_describe`. A missão registrou 24 eventos. O driver reportou o clique
como `effect=unverifiable`; o runner promoveu o recibo a `confirmed` só depois
de ler o marcador independente do aplicativo. `observed.json` entrou no
Artifact Store por SHA-256. O resultado e o banco ficam no diretório da
execução. A credencial Ollama Cloud autorizada foi lida somente em memória e
não consta no repositório ou artefato. O servidor não atestou a identidade do
modelo efetivamente usado.

O primeiro probe exploratório também produziu os três efeitos, mas o script
contava `tool_call` como ferramenta final em vez de expandir as chamadas
`computer_use` contidas nele; seu status `failed` não representava o efeito.
O primeiro runner formal parou antes do modelo porque a tarefa não havia sido
solicitada no Event Log antes do vínculo. Esses erros do teste foram corrigidos
antes dos dois resultados acima.

## Limites

O runner informa PID, janela e botão da fixture; não demonstra descoberta
autônoma de aplicativos arbitrários. O LLM teve uma tarefa sintética e um
modelo cloud solicitado, não uma distribuição ampla de missões. Não houve
queda do processo principal, troca de máquina, site externo ou VPS. A resposta
final do modelo contém detalhes não literais da página; só os efeitos
independentes e o Event Log sustentam a conclusão.
