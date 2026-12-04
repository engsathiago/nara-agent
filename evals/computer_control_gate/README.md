# Gate local de terminal e navegador da Nara

Esta bancada opt-in usa as ferramentas reais `terminal` e `browser_exec` do
runtime Nara contra uma página HTTP própria em `127.0.0.1`. Cria um perfil
`NARA_HOME` descartável dentro do diretório de saída e não toca em contas,
abas ou navegadores pessoais. O terminal calcula o SHA-256 do HTML congelado.
O navegador abre a página e clica num formulário que gera um único POST. Um
verificador separado consulta o estado do servidor fora do navegador. O gate
encerra a sessão e o daemon controlados pela Nara, abre outra sessão e exige
que o estado persista em um envio, sem repetir o POST. Missão, dois recibos,
artefato de observação e verificação são ligados pelo Mission Control.

Na raiz do repositório:

```sh
source ./activate
python -m evals.computer_control_gate.run_gate \
  --root /private/tmp/nara-computer-control-ensaio
```

O diretório de saída deve ser novo. `result.json` dá o resumo; `observed.json`
contém as respostas reais das ferramentas, e o Event Log fica em `missions.db`.
O comando retorna 0 somente quando o estado do servidor confirma exatamente
um POST antes e depois do reinício do navegador. Um relato de sucesso do
`browser_exec` sem POST observável não encerra a missão: o recibo falha e a
missão termina `failed`. O runner interrompe apenas os processos de browser
que seu próprio processo controlou.

Prova real em 29/11/2026:
`/private/tmp/nara-computer-control-live-20261129c/result.json`. O gate
passou com `terminal`, `browser_exec`, um envio independente, reconexão da
sessão do browser, missão `completed` e 11 eventos. Dois testes contratuais
passaram, incluindo uma ferramenta que afirma sucesso sem enviar POST.

Este teste demonstra a ligação local de terminal, navegador e verificação.
Não mede uso de mouse no sistema, autenticação, sites públicos, modelo LLM,
retomada após queda do processo principal da Nara nem o gate amplo de
controle do computador descrito no datasheet.

## Terminal, navegador e AppKit na mesma missão

No macOS, use o runner conjunto para verificar as três superfícies com o mesmo
identificador de missão e o mesmo `missions.db`. O desktop usa a janela AppKit
do gate AX. O runner só envia um clique por índice quando a janela corresponde
ao PID e ao título da fixture e a captura AX mostra um único botão
`Confirmar Nara`. Depois, exige que o app tenha gravado o marcador `clicked`
e recaptura a mesma janela. O rótulo `CLICKED` pode não aparecer na árvore AX
do CuaDriver; o marcador escrito pelo handler do botão é a prova independente
do efeito, e essa limitação fica explícita no resultado.

Na raiz do repositório, com CuaDriver autorizado pela Acessibilidade do macOS e
com a sessão gráfica disponível:

```sh
scripts/run-in-nara-env scripts/nara-python \
  -m evals.computer_control_gate.run_multisurface \
  --root /private/tmp/nara-multisurface-ensaio
```

O diretório de saída deve ser novo. `--driver` aceita o caminho para outro
executável CuaDriver. `result.json` dá o estado final, `observed.json` registra
as chamadas e observações e `missions.db` guarda os recibos e a verificação.
O código de saída é 0 quando a missão chega a `completed` após confirmar as
três etapas, ou 2 quando uma etapa bloqueia. Os recibos já confirmados
permanecem disponíveis. Se houve algum efeito observável de escrita antes do
bloqueio, a missão fica em `needs_input` para inspeção.

O reinício coberto pelo runner é o da sessão do navegador. A prova usa uma
página loopback e um app nativo criados para o ensaio. Ela cobre as três
superfícies locais do Gate 5.

## Seleção de ferramenta por um LLM real

`run_model_browser.py` dá a mesma página própria a um `AIAgent` real com
`terminal`, `browser` e `computer_use` disponíveis. O agente deve escolher
`browser_exec` e submeter o formulário uma vez. O servidor loopback conta os
envios independentemente da resposta final do modelo. O gate só passa se a
conversa termina, todas as ferramentas usadas são `browser_exec` e há
exatamente um POST. Cada execução usa um `NARA_HOME` e navegador descartáveis.

```sh
scripts/run-in-nara-env scripts/nara-python \
  -m evals.computer_control_gate.run_model_browser \
  --provider custom --model qwen3.5:4b \
  --root /private/tmp/nara-model-browser-local

NARA_CLOUD_PROBE_ENV_FILE=/caminho/privado/credenciais.env \
  scripts/run-in-nara-env scripts/nara-python \
  -m evals.computer_control_gate.run_model_browser \
  --provider ollama-cloud --model glm-5.3-flash:cloud \
  --root /private/tmp/nara-model-browser-cloud
```

O arquivo de credenciais só é lido em memória; nenhuma chave entra no
`result.json`. Use diretórios de saída novos. `result.json` guarda chamadas,
tempo, resposta final e contador independente. Os nomes dos modelos são os
solicitados pelo cliente; o servidor de inferência não os atesta neste gate.
O runner mede um caso sintético. Não substitui o gate determinístico de três
superfícies nem prova seleção geral de modelos.

## Missão planejada pelo LLM nas três superfícies

`run_model_multisurface.py` dá ao `AIAgent` uma única missão ligada ao
Mission Control. O agente precisa calcular o hash pelo terminal, submeter a
página pelo navegador e capturar/clicar uma janela AppKit própria com
`computer_use`. O runner prepara um perfil isolado, identifica previamente o
PID, o ID da janela e o botão exato e limita ações de desktop a essa fixture.
A captura enviada ao modelo exclui itens globais de menu que o macOS inclui
mesmo numa janela selecionada.

```sh
NARA_CLOUD_PROBE_ENV_FILE=/caminho/privado/credenciais.env \
  scripts/run-in-nara-env scripts/nara-python \
  -m evals.computer_control_gate.run_model_multisurface \
  --root /private/tmp/nara-model-multisurface-ensaio
```

O diretório deve ser novo. O gate exige o hash na saída do terminal, exatamente
um POST contado fora do navegador, marcador `clicked` escrito pelo aplicativo,
captura AX e clique nas chamadas do modelo, recibos confirmados e missão
`completed`. Um resultado `effect=unverifiable` do driver é reconciliado pelo
marcador antes de concluir. `observed.json` é o artefato imutável de
verificação; `result.json` contém o estado final e `profile/plugin-data/`
preserva o Event Log da missão. A credencial cloud só é lida em memória.

Esta prova dá ao modelo o alvo exato do aplicativo; ela não demonstra descoberta
de um app arbitrário, controle irrestrito do PC, retomada após queda do processo
ou identidade do modelo atestada pelo servidor. O alvo é descartável e o teste
não depende da VPS.
