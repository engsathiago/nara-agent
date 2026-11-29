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
