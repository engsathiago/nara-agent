# TextEdit real com recibos e arquivo verificado — 03/12/2026

O gate opt-in `evals.native_mouse.real_textedit_gate` usa o `computer_use` de
produção num perfil descartável e um arquivo criado pela própria bancada. A
janela TextEdit foi descoberta pelo título único, sem depender do nome
localizado do aplicativo (`Editor de Texto` neste Mac). O driver capturou AX
com 1346×878 pixels e 154 elementos. O clique pelo índice da área de texto
retornou `ok=false`; uma captura nova manteve o texto original e forneceu a
coordenada alternativa do mesmo campo. O clique por coordenada foi entregue,
`cmd+a` e `type` foram executados, e AX nova leu o texto esperado. `cmd+s`
retornou efeito não verificável; a leitura independente do arquivo no disco
confirmou os bytes exatos depois do salvamento.

A primeira execução do novo gate concluiu a missão e confirmou os dois
recibos, mas o AppleScript usado para fechar o documento atingiu o timeout;
o runner saiu 1 sem `result.json`. O arquivo e o banco preservaram a prova.
O encerramento mudou para fechar o aplicativo que a própria bancada iniciou.
Na segunda execução, `result.json` registrou `passed`, limpeza confirmada,
missão `completed`, 11 eventos, recibos `text-entry` e `save-file` com efeito
`confirmed` e verificação `pass`. A consulta posterior não encontrou processo
TextEdit. A terceira execução, após acrescentar essa checagem de processo ao
próprio gate, também passou com 11 eventos e limpeza confirmada. O critério
foi então limitado aos bytes do arquivo efetivamente verificados. A quarta
execução passou com esse critério e o código final. Seus hashes:

| Artefato | SHA-256 |
| --- | --- |
| Arquivo salvo | `4d2335b2ee01b3542670b090bba9710268ad57414f66a94bcdb8b76a49899284` |
| `evidence.json` | `3b75c518d093bda4ca558cabdaefb16bfe36a0874a760b4f21f87623b7943f9e` |
| `result.json` | `487fe83b9420fd047f764c398cdccd7fc470de65ae7ce5154a113b70cfd2b2ca` |

Os perfis locais ficam em `/private/tmp/nara-real-textedit-gate-20261203-a`,
`/private/tmp/nara-real-textedit-gate-20261203-b` e
`/private/tmp/nara-real-textedit-gate-20261203-c` e
`/private/tmp/nara-real-textedit-gate-20261203-d`. A quarta execução usou
ações determinadas pela bancada, sem planejamento por LLM. Isto prova um
percurso real em **um** aplicativo macOS e um arquivo próprio; não prova
controle geral do Desktop, repetibilidade estatística, modelo autônomo ou
retomada depois de queda durante a ação.
