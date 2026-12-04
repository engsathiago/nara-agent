# Nara: seleção de navegador pelo AIAgent, 04/12/2026

## Objetivo e método

Comparar, no mesmo código e com perfis descartáveis, se um LLM consegue
escolher `browser_exec` e enviar uma vez um formulário de teste. A página
HTTP pertence à bancada Nara e escuta apenas em `127.0.0.1`. O contador do
servidor é lido fora do navegador; resposta final do LLM não é prova de efeito.
O agente recebeu `terminal`, `browser` e `computer_use`. O gate falha se
qualquer ferramenta além de `browser_exec` for usada ou se o contador não for
exatamente um.

Runner: `evals/computer_control_gate/run_model_browser.py`.
Artefatos locais:

- Cloud: `/private/tmp/nara-model-browser-gate-cloud-20261204/result.json`.
- Local: `/private/tmp/nara-model-browser-gate-local-20261204/result.json`.

## Resultado observado

| Modelo solicitado | Ferramentas do AIAgent | POSTs independentes | Tempo | Resultado |
| --- | --- | ---: | ---: | --- |
| `glm-5.3-flash:cloud` | 4 × `browser_exec` | 1 | 25,51 s | passou |
| `qwen3.5:4b` local | 2 × `browser_exec` | 0 | 83,64 s | falhou |

O modelo cloud relatou ter clicado e exibiu `nara-owned-commit:1`; o POST
independente confirmou o efeito. Ele acrescentou um emoji inexistente ao
título da página na resposta final, portanto o texto final não é uma cópia
literal confiável da página. O modelo local concluiu que dependências do
navegador faltavam; a mesma bancada acabara de funcionar com o modelo cloud.
Os resultados `browser_exec` salvos no `state.db` temporário mostram, nas
duas tentativas do modelo local, `NameError: name 'browser' is not defined` e
`ModuleNotFoundError: No module named 'browser'` no código que ele próprio
gerou. Esse diagnóstico final do modelo local não estabelece uma falha de
instalação do navegador; a falha observada foi o uso de uma API inexistente
pelo modelo neste ensaio.

A credencial Ollama Cloud autorizada foi lida de um arquivo local somente em
memória e não foi gravada em código nem nos resultados. O modelo solicitado
foi registrado pelo cliente; o servidor de inferência não atestou a identidade
do modelo. A URL e a porta da fixture mudam a cada execução, de modo que os
hashes dos prompts literais são diferentes embora a instrução seja equivalente.

## Alcance

O resultado justifica usar um modelo mais capaz nos próximos ensaios de
navegação e poupar o modelo local para tarefas que ele tenha passado. Ainda
faltam uma bateria com mais casos e repetições, roteamento automático medido,
uma missão completa planejada pelo LLM nas três superfícies, aplicativos
arbitrários e retomada após queda do processo principal.
