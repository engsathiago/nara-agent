# Captura de aplicativo macOS fora da fixture — 03/12/2026

Num perfil descartável, a Nara abriu a Calculadora do macOS e a listou pelo
`computer_use` como `Calculadora`. A janela apareceu em `list_windows`, mas
`capture(mode=ax)`, `capture(mode=vision)` e `capture(mode=som)` devolveram
`0x0`, sem imagem nem elementos. Não houve clique, digitação ou outra ação no
aplicativo. O `nara computer-use doctor --json` informou permissões de
Acessibilidade e Gravação de Tela concedidas; a CLI selecionou cua-driver
0.21.0 enquanto o serviço informou 0.23.2. Ao testar o binário do serviço,
uma captura informou ID de janela vencido. A diferença de versões e a mudança
de janela são fatos observados, não causas comprovadas da captura vazia.

Antes desta correção, `computer_use` apresentava a captura vazia como uma
observação normal. Agora o backend apaga o alvo ativo quando a captura não
contém imagem nem elementos, e a ferramenta devolve
`code=capture_unavailable` com instrução para listar as janelas novamente.
Os testes cobrem o backend, o recibo exposto ao agente e o limite AX anterior;
os dois novos casos falharam na base sem a correção. O arquivo local
`/private/tmp/nara-calculator-real-app-20261203-a/capture.json` conserva a
primeira resposta vazia.

Este ajuste impede que a Nara interprete `0x0` como tela utilizável. **Não**
resolve a captura da Calculadora nem comprova controle de aplicativos
arbitrários. A próxima prova desse gate precisa capturar uma janela real com
imagem ou AX, executar um efeito reversível e confirmá-lo de modo independente.
