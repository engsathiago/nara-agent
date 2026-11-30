# Grant de memória por worker

Revisão auditada: f8644f0480. O modo de delegação atual não admite um grant de leitura por item vinculado ao filho. Nenhuma configuração de produção foi alterada.

## O que a verificação distingue

| Fronteira existente | Evidência | Limite |
| --- | --- | --- |
| Perfil para histórico de sessões | O teste TestCrossProfileRead usa dois bancos temporários e o handler registrado. O filho recebe o item do perfil ativo. O segundo perfil é negado por nome e por link, sem conteúdo na resposta. | Dois filhos que compartilham um perfil não recebem coleções independentes de itens. |
| Cliente HTTP/MCP para memória temporal | O teste do gateway autentica clientes de leitura, aplica o escopo do projeto e restringe recibos ao cliente. | O cadastro de clientes é estático. O spawn não cria uma identidade dessas para o worker, nem revoga uma credencial ao concluí-lo. |
| Worker profile v1 | A prova local de validação aplicou uma declaração sintética de grant aos perfis session_search, file, terminal e mcp-generic-fixture. O parser recusou os quatro com o mesmo erro de formato. | A recusa também alcança a configuração mínima. Ela não comprova concessão, leitura nem isolamento por worker. A validação do formato sem grant também não é autorização para iniciar ferramentas. |

## Dependências no caminho real

O construtor em tools/delegate_tool.py entra em delegated_child_context sem a identidade antes de inicializar AIAgent e só depois coloca o identificador de subagente no objeto. A execução das tentativas em tools/delegate_tool_child_run.py usa o ID de sessão. agent/memory_caller_scope.py verifica o perfil proprietário do provedor. Inserir um novo atributo no perfil não comprovaria que esses três pontos representam o mesmo titular.

A lista de toolsets governa ferramentas do modelo. Há canais independentes, entre eles as mensagens prefill herdadas, contexto fornecido pelo principal, backend nativo e seus recursos, checkpoints do provedor e hooks que podem fornecer contexto antes da inferência (agent/turn_context.py). A recusa de file/terminal/plugins na lista declarada é necessária, mas o isolamento exige uma decisão também sobre esses canais e sobre as ferramentas realmente apresentadas e executáveis.

## Menor fronteira proposta

1. Criar um modo dedicado de worker de leitura. O supervisor reserva uma identidade de execução antes do construtor e registra o vínculo a perfil, missão, sessão, expiração e conjunto imutável de IDs de memória. O modelo só recebe os dados permitidos e não recebe o segredo. Uma retomada exige validação pelo supervisor; conclusão, cancelamento e expiração invalidam a concessão.
2. Antes de criar o filho, permitir somente o leitor de memória auditado nesse modo. Recusar explicitamente file, terminal, session_search geral, execução de código, subdelegação, plugins/MCP genéricos, backends nativos com ferramentas próprias e fallbacks incompatíveis. Conferir o handler efetivo, impedir adições tardias, carregar apenas serviços aprovados e iniciar com contexto limpo. O principal pode enviar uma instrução de trabalho, mas a proteção não poderá afirmar que detecta dados que ele próprio copiar deliberadamente nessa instrução.
3. Manter o banco original no processo supervisor. O leitor aceita exclusivamente IDs contidos no grant do chamador. Busca, histórico, correções e recibos devem filtrar referências antes da resposta, ou permanecer desabilitados. O worker não monta o perfil original nem herda credenciais de serviços. Selecionar um template de ferramentas não substitui essa separação para um backend que possa executar código fora do dispatcher.
4. Provar com dois filhos no mesmo perfil e dois itens sintéticos. Capturar a requisição real de modelo e as respostas do broker: cada filho recebe apenas seu item; o item do irmão e a reutilização depois da revogação são negados; uma retomada válida preserva a lista; criar um filho com ferramenta incompatível não produz chamada do modelo. Testar falha do supervisor e fallback de rota. Deixar o modo convencional de delegação funcionando.

O gate de isolamento por worker continua aberto. As provas de perfil e de cliente são controles independentes e não substituem o teste vertical com grants.
