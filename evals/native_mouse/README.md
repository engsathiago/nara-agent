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

Para testar a escolha de ações pelo modelo local, use um diretório novo com
`python -m evals.native_mouse.llm_gate --root /private/tmp/novo-diretorio`.
O `AIAgent` da Nara recebe somente a geometria AX da janela própria e devolve
um plano JSON. Antes de qualquer entrada no computador, o gate confere que o
clique cai dentro do campo, que o texto é o esperado e que o botão pertence à
janela. O plano passa pelas mesmas chamadas de produção de `computer_use` e
pelo mesmo verificador independente. O modelo não recebe ferramentas diretas;
este ensaio mede planejamento guiado por LLM mais execução supervisionada.
O planner roda em grupo de processos próprio com prazo rígido de 90 segundos.
Se exceder, o gate encerra apenas esse grupo, registra `blocked` e fecha sua
janela AppKit. `run_budget_seconds` no `AIAgent` é orçamento do turno, não
interrompe por si só um stream lento.

Para testar escolha de janela e sequência completa de ações com um modelo cloud,
use `NARA_CLOUD_PROBE_ENV_FILE=/caminho/privado/credenciais.env scripts/nara-python
-m evals.native_mouse.two_window_cloud_action_gate --root /private/tmp/novo-diretorio`.
O arquivo deve conter `OLLAMA_API_KEY`; o gate lê a chave somente no processo
do planner e não a copia para o recibo. Ele abre duas janelas descartáveis da
Nara, pede ao modelo um único JSON com o ID da janela Report e as três ações,
valida o plano antes de input e verifica que Draft ficou intacta. A execução
usa `computer_use`, Mission Store, Receipt Store e verificação independente.
O ensaio não concede controle de aplicações arbitrárias ao modelo.

Para conferir o caminho de `computer_use` em um aplicativo instalado no macOS,
rode `scripts/nara-python -m evals.native_mouse.real_textedit_gate --root
/private/tmp/diretorio-novo`. O gate só inicia se o TextEdit não estiver
rodando. Ele cria um arquivo próprio no diretório temporário, abre sua janela,
usa AX e a coordenada alternativa fornecida pelo driver quando necessária,
digita, salva e confere os bytes em disco fora do driver. Mission Control
registra dois recibos e verificação independente. O gate fecha o aplicativo
que abriu. Não usa LLM para planejar ações e não valida outros aplicativos.
