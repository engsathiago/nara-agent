# Gate 5: AX recuperado, coordenadas ainda não repetíveis — 04/12/2026

Após o reinício da máquina, `orca computer permissions --json` informou
Accessibility e Screenshots concedidos. Uma leitura da janela real do Finder
retornou árvore AX e imagem. A fixture AppKit própria do gate AX foi executada
em `/private/tmp/nara-cua-ax-gate-live-20261204a`: o caminho de produção
`model_tools.handle_function_call("computer_use", ...)` capturou o botão,
enviou `AXPress` e o aplicativo escreveu `clicked\n` independentemente.
`result.json` registrou `status=passed`, PID 242, janela 396 e elemento 1.
O driver classificou o efeito como `unverifiable`; a prova vem do arquivo do
aplicativo, não dessa classificação.

O gate distinto de clique por coordenadas falhou antes de enviar input. Na
primeira execução, a janela empacotada foi listada com ID 408, mas o
`cua-driver` declarou esse ID obsoleto na captura. A bancada passou a relistar
uma única vez o mesmo PID, título e nome de aplicativo antes de qualquer
clique. Na segunda execução, `/private/tmp/nara-cua-coordinate-live-20261204b`,
a captura da janela 414 ainda retornou vazia; o resultado continuou
`status=blocked`. Nenhum clique da Nara foi enviado em nenhuma das duas
execuções.

Para separar falha do macOS de falha da rota Nara/CuaDriver, o aplicativo
empacotado foi reaberto como PID 1949. `orca computer get-app-state` capturou
imagem 960×544 e árvore com `Confirmar Nara` na janela 422. Um clique do
**Orca**, na coordenada local (240, 192), mudou o rótulo para `CLICKED` e o
aplicativo escreveu o marcador `clicked\n`; depois o processo foi encerrado.
Esse clique não foi feito pelo runtime da Nara e não libera o gate dela.

O estado atual é: AX semântico da Nara passou uma vez nesta sessão; captura e
clique por coordenadas da janela `.app` ainda não passaram pelo `cua-driver`
0.23.2. O resultado do Orca indica que a janela e o input do sistema estavam
operáveis, mas não prova a causa específica da captura vazia no CuaDriver.
O gate terminal → navegador → desktop na mesma missão continua aberto até
executar e verificar seus três efeitos num único recibo.
