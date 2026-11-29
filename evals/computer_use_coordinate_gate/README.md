# Gate de clique por coordenadas no macOS

Este gate opt-in abre uma janela AppKit própria e usa o `computer_use` da Nara.
Ele exige PID, título, nome do aplicativo e `window_id` exatos. Uma captura AX
válida deve mostrar a janela e o botão **Confirmar Nara**. O ponto central do
botão é transformado de coordenadas AX do desktop para pixels locais da imagem
da janela. O gate só marca `passed` quando o aplicativo grava `clicked` em um
arquivo próprio, lido fora do driver. Um `ok: true` ou `effect: unverifiable`
sozinho nunca é aceito. Se a captura falhar, nenhum clique é despachado. O
perfil `NARA_HOME` é isolado e o aplicativo é encerrado ao final.

Na raiz do repositório, em macOS com CuaDriver:

```sh
source ./activate
python -m evals.computer_use_coordinate_gate.run_gate \
  --root /private/tmp/nara-coordinate-gate-ensaio
```

O diretório deve ser novo. Pode-se passar `--driver` para indicar outro
CuaDriver. O resultado fica em `result.json`. O gate não instala componentes,
não altera permissões e não toca em apps ou contas pessoais.

## Resultado observado em 29/11/2026

O resultado da execução real em
`/private/tmp/nara-coordinate-gate-live-20261129b/result.json` foi **blocked**.
A janela própria apareceu em `list_windows`, mas `capture(mode=ax)` retornou
`0x0` com zero elementos. O fallback CLI também retornou vazio. Em tentativa
anterior na mesma janela, o driver informou `px_capture_unavailable`:
ScreenCaptureKit não capturou o `window_id`, e `screencapture -l` também não
conseguiu criar a imagem. O doctor da Nara confirmou permissões de
Acessibilidade e Gravação de Tela, mas marcou a prova direta de ScreenCaptureKit
como não executada. Por isso, o gate encerrou sem clique. Não há comprovação de
clique por coordenadas nesta máquina até que a captura da janela volte a
funcionar.

Uma captura AX anterior da janela AppKit mostrou a janela `(90,620,480,272)`
e o botão `(219,786,222,52)` em pontos do desktop. O driver recusou um clique
com o centro AX `(330,812)` em background, interpretando-o como ponto local
`(165,406)` fora de uma janela `480×272`. Essa resposta sugere que sua entrada
em coordenadas usa pixels locais à janela na escala Retina, enquanto o resumo
AX fornecido pela Nara descreve pontos do desktop. A transformação calculada
para aquela captura seria `(480,384)` pixels locais. Os testes cobrem essa
transformação; nenhum clique real nesse ponto foi confirmado, pois as capturas
seguintes falharam. A rota AX por índice já tem gate próprio e estado confirmado.
