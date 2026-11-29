# Gate macOS de mouse e acessibilidade da Nara

Este gate opt-in compila uma janela AppKit temporária própria e usa o runtime real
`computer_use` da Nara para `list_windows`, `capture(mode=ax)` e `click(element=N)`.
O PID, o título, o identificador da janela e o botão **Confirmar Nara** precisam
coincidir antes de autorizar o clique. O aplicativo escreve um arquivo `clicked`
somente quando seu botão recebe a ação. O gate lê esse arquivo fora do driver e
só passa se o conteúdo for exato. O perfil `NARA_HOME` é isolado; a janela é
encerrada ao final. Não usa contas nem aplicativos pessoais.

Na raiz do repositório, em um macOS com CuaDriver e permissões de
Acessibilidade e Gravação de Tela já concedidas:

```sh
source ./activate
python -m evals.computer_use_ax_gate.run_gate \
  --root /private/tmp/nara-cua-ax-gate-ensaio
```

O diretório deve ser novo. `--driver` permite indicar outro executável
CuaDriver. O resultado fica em `result.json`. O status 0 exige o efeito
independente; `ok: true` da ferramenta apenas prova que o evento foi enviado.
O gate não faz instalação nem altera permissões do macOS.

Prova local de 29/11/2026:
`/private/tmp/nara-cua-ax-gate-live-20261129d/result.json` passou com
`computer_use click(element=1)`, AXPress no botão da janela AppKit própria e
estado independente `clicked`. O driver retornou `effect: unverifiable`, e a
recaptura AX não exibiu o texto do rótulo após o clique. A prova do efeito é o
arquivo escrito pelo aplicativo. Uma janela Tkinter anterior foi capturada,
mas seus componentes internos não apareceram na árvore AX e os cliques por
coordenadas (background e foreground) não alteraram seu estado. O gate não
prova clique por pixel, controle de apps arbitrários ou operação sem as
permissões TCC presentes nesta máquina.
