# Gate nativo de mouse e texto

`python -m evals.native_mouse.run_gate --root /private/tmp/novo-diretorio` abre uma
janela AppKit própria, captura a árvore de acessibilidade pelo `computer_use` da
Nara, clica no campo, digita uma string conhecida e aciona o botão Record.
O gate exige PID e título exatos, leitura de volta do campo, e um JSON que a
própria janela só grava quando recebe o clique. Mission Store, Receipt Store,
Artifact Store e verificação independente usam o perfil temporário. O processo
da janela e a sessão do driver são encerrados ao final. O gate nunca abre outro
aplicativo ou conta.

Em macOS, requer `clang`, CuaDriver e permissões de Acessibilidade/Gravação de Tela.
`result.json` contém `passed` apenas com efeito observado; `evidence.json` e
`missions.db` preservam a trilha. A ação usa o caminho real de `model_tools`
para `computer_use`; não demonstra que um LLM escolhe sozinho o alvo, que sites
externos funcionam ou que outras máquinas possuem as mesmas permissões.
