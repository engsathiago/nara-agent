# Nara — Especificação consolidada do produto

Versão do documento: 1.3
Data: 2026-11-23
Estado: implementação local consolidada; capacidades externas continuam condicionadas aos seus gates
Nome definitivo: **Nara**
Comando: `nara`
Frase de ativação do produto: **“Ei, Nara”**, com detector próprio ainda a treinar e validar

## 1. Resumo do produto

Nara é uma agente pessoal autônoma, persistente e multimodelo. Ela conversa por
texto e voz, opera o computador, navega na internet, cria equipes temporárias de agentes,
trabalha durante horas ou dias, recupera-se de interrupções, verifica os próprios resultados e
transforma experiências comprovadas em memória, skills e melhorias versionadas.

Não será apenas um chatbot com muitas ferramentas. O produto será organizado ao redor de
**missões duráveis**:

> A pessoa entrega um objetivo. A Nara define o que significa terminar, planeja, escolhe os
> agentes e modelos, executa, observa o resultado, corrige falhas, comprova a conclusão e guarda o
> que aprendeu para a próxima missão.

O diferencial pretendido não é possuir uma função que nenhum outro projeto tenha. É integrar as
melhores funções sob uma única autoridade de missão, com memória compartilhada, execução
durável e provas reais de funcionamento.

**Prioridade desta revisão:** registrar a aceitação local de execução, retomada, aprendizado,
evolução, equipes, frota local, voz lógica, escritório visual, laboratórios e políticas. As próximas
promoções dependem de dataset acústico, VPS, credenciais, contas ou dados futuros e não são
simuladas pela implementação local.

“Aprender” terá três significados explícitos:

1. **Factual:** reter, recuperar e corrigir fatos com fonte.
2. **Procedimental:** extrair procedimentos, testá-los em tarefas novas e reutilizá-los.
3. **Evolutivo:** comparar mudanças no sistema e promover somente melhorias demonstradas.

Alterar pesos do modelo é uma linha futura de treinamento, distinta de memória, skills e
otimização de prompts. Não é requisito para a primeira autonomia útil. Acesso amplo será feito
por adapters observáveis; a competência será medida por tarefa, sem promessa de “fazer tudo”.

## 2. Ficha técnica resumida

| Item | Definição |
| --- | --- |
| Categoria | Agente pessoal autônomo e plataforma local de agentes |
| Base técnica | Projeto upstream MIT v0.23.1, congelado no commit `3b421578588243f920886e6fe79a6faa87ea026e`; procedência em `UPSTREAM_PROVENANCE.md` |
| Projeto local | `/Users/fate/Desktop/Nara` |
| Identidade atual | Nara |
| Comando principal | `nara` |
| Versão local da base observada | base v0.23.1 mais a linha Nara publicada em `engsathiago/nara-agent`; manifesto limpo fixa cada release por commit e SHA-256 |
| Licença da base | MIT |
| Runtime principal | Python 3.14 |
| Desktop | Electron/TypeScript |
| Interfaces | CLI/TUI, Desktop, Web e gateways de mensagens |
| Estado local | `~/.nara` no macOS/Linux e `%LOCALAPPDATA%\nara` no Windows |
| Modelos | Qwen 3.5 4B local via Ollama como baseline validado; modelos locais ou cloud continuam substituíveis por provider |
| Protocolos | MCP, ACP e A2A onde aplicável |
| Extensão | Plugins, skills, adapters e serviços opcionais |
| Política atual | PDP Nara `default-observe-only-v1`, sem regras adicionais de recusa; limites do LLM/provedor continuam existindo |
| Palavra de ativação | “Ei, Nara”; modelo acústico próprio pendente de treino e avaliação |
| Política futura | Novas regras entram somente por versão staged, promoção explícita e rollback no módulo central já implementado |
| Prioridade de construção | Continuidade → aprendizado entre sessões → estudo ativo → evolução → escala → interfaces |
| Publicação | Repositório e documentação Pages públicos em `github.com/engsathiago/nara-agent` e `engsathiago.github.io/nara-agent/docs/`; instalador de fonte disponível; instalador assinado e feed próprio ainda pendentes |

## 3. Estado de implementação registrado

A fundação abaixo deriva da base registrada na versão 0.1. A identidade técnica foi migrada para
Nara: pasta, executáveis, pacotes, imports, variáveis, serviços e superfícies. As verificações da
migração ficam em `research/NARA_RENAME_VALIDATION_2026-11-17.md`. Em 23 de novembro de 2026, os
pacotes de autonomia, memória, aprendizado, evolução, especialistas, frota local, voz lógica,
Nara Office, laboratórios, política e recuperação passaram pela aceitação local descrita nesta
seção. Gates que dependem de hardware, dados, credenciais ou infraestrutura externa permanecem
explicitamente separados.

### 3.1 Concluído na fundação

- projeto separado da instalação legada;
- base upstream v0.23.1 preservada como núcleo;
- renomeação de produto, pacotes, executáveis, diretórios e variáveis para Nara;
- comando local `nara` funcionando no ambiente do checkout;
- Qwen 3.5 4B local respondendo via Ollama com contexto configurado em 64 mil tokens e chamada real
  da ferramenta `nara_policy_status` confirmada no loop completo do agente;
- gateway instalado como serviço de usuário do macOS, supervisionado por `launchd`, com início no
  login e reinício automático após falha;
- dados isolados no namespace `~/.nara`;
- identidade consolidada em `/Users/fate/Desktop/Nara`, comando `nara` e namespace `NARA_*`;
- migração do estado para `~/.nara`, com o alias temporário de compatibilidade já removido;
- política local concentrada em `nara_agent/nara_security.py`;
- ponte única de política em `agent/nara_security_bridge.py`;
- modo local inicial permissivo, posteriormente centralizado no PDP versionado em `observe_only`;
- CLI/TUI, Desktop, gateways, ferramentas, plugins, skills, cron, memória e delegação herdados da
  base;
- plugin oficial REA 0.2.0 instalado e habilitado em `~/.nara/plugins/rea`, com servidor MCP
  `rea-agents@6.7.0` inicializado e 207 ferramentas enumeradas;
- Ghidra 12.1.4 e JDK 21 detectados pelo REA para análise nativa; Hopper, IDA, JADX e Kuna permanecem
  engines opcionais não configurados;
- documentação de arquitetura evolutiva, contrato de construção e pesquisas de mercado.

### 3.2 Disponível na base, mas ainda não promovido como diferencial Nara

Essas capacidades possuem código ou interfaces herdadas. Elas precisarão de testes verticais no
produto novo antes de serem anunciadas como prontas:

- conversa no terminal e no Desktop;
- seleção de providers e modelos;
- execução de terminal, arquivos, navegador e computer use;
- gateways para Telegram, Discord, Slack, WhatsApp, Signal, e-mail e outras plataformas;
- tarefas agendadas e cron;
- delegação para subagentes;
- memória persistente e busca de sessões;
- criação e uso de skills;
- MCP, ACP e plugins;
- backends local, Docker, SSH e sandboxes remotos;
- ferramentas de voz e wake word presentes no código;
- dashboard e observabilidade já existentes na base.

### 3.2.1 Núcleo de continuidade e aceitação local operacionais

- WP-00: scorecard executável e fixture versionada de continuidade em
  `evals/mission_continuity/`;
- WP-01: contratos versionados e invariantes para missão, evento, recibo, artefato, verificação e
  lease de worker;
- WP-02: plugin `mission_control` com event log SQLite append-only, projeção transacional,
  idempotência, reconstrução e CLI `nara mission`;
- WP-03: pedido de tarefa persistido antes do efeito, criação pela API pública
  `ctx.dispatch_tool("kanban_create")`, vínculo ao ID canônico do Kanban e sincronização pelos
  hooks de conclusão e bloqueio;
- WP-04: Receipt Store de efeitos externos no mesmo event log, Artifact Store endereçado por
  SHA-256, hooks reais `pre_tool_call`/`post_tool_call`, offload de resultados grandes e gate de
  verificação independente para todos os critérios da missão;
- WP-05: fixture vertical que delega o efeito a outro processo, injeta queda depois da escrita e
  antes da confirmação, reconstrói a missão em outro interpretador, reconcilia por hash, observa o
  resultado por browser simulado (parser HTML) e conclui após reabrir as evidências;
- prova executada em diretório temporário: SIGKILL no worker local, reconstrução em PID distinto,
  um único efeito, dois receipts confirmados, artefato recuperável e missão concluída com zero
  critérios pendentes. No Windows, o cenário usa a saída simulada 86.

Na manutenção do gateway, o Mission Control recupera o vínculo de uma tarefa
cuja criação já foi gravada no Kanban antes da queda do processo. A busca usa
o quadro e a chave de idempotência guardados no pedido da missão. O teste
com `SIGKILL` reabre o perfil em outro processo, executa duas manutenções e
confirma um único vínculo à tarefa existente. Quando a queda antecede a
criação no Kanban, a manutenção do gateway agora repete o pedido persistido
com a mesma chave e vincula o único cartão criado. Ela só repete pedidos
anteriores ao início do processo atual, para não disputar uma chamada ativa.
O ensaio com `SIGKILL` cobre os dois lados da criação e o vínculo após reinício;
a retomada do turno de conversa interrompido segue aberta.

WP-00 a WP-05 estão `operational` no perfil local suportado. A líder está ligada ao goal da
sessão, ao Capability Router, ao cron canônico, ao supervisor, aos leases reais do Kanban e ao
Experience Ledger. A aceitação manual `nara-local-acceptance-20261123` percorreu sete eventos
duráveis, anexou o manifesto de release por conteúdo, exigiu verificador diferente do executor e
terminou `completed` com a verificação `pass`. A conversa textual e uma chamada real de ferramenta
também passaram com o provider Ollama. Em 29/11/2026, um gate adicional criou a missão
pela CLI, leu-a por duas instâncias HTTP autenticadas do dashboard e confirmou os
mesmos dois eventos após transição, sem duplicata; acesso sem token recebeu 401.
Isso prova a projeção compartilhada CLI/API em perfil temporário, não o cliente
Electron nem retomada pelo gateway. Recibo: `research/NARA_MISSION_SURFACE_GATE_2026-11-29.md`.
A ferramenta pública `nara_mission_resume` agora vincula atomicamente uma missão à sessão
fornecida pelo runtime; testes concorrentes mostram um único vínculo por missão e uma única
missão não terminal por sessão. O registro de ferramentas real persiste o goal e retoma a missão
sem evento duplicado. O gate cobre a chamada local da ferramenta; não cobre ainda um turno
real em mensageiro nem a ação correspondente no Electron. Recibo:
`research/NARA_MISSION_GATEWAY_RESUME_2026-11-29.md`.
O chat agora também pode **iniciar** uma missão: `nara_mission_start` recebe
objetivo e critérios, enquanto o runtime fornece sessão e ID da chamada.
Repetição e reconstrução preservam uma única missão; uma segunda missão ativa
é recusada. Um gate com modelo controlado e dois ensaios positivos com Ollama
local atravessaram chat HTTP, Tool Search, Mission Store, goal, CLI e dashboard.
O ensaio local com pedido vago ampliou indevidamente o objetivo e foi
rejeitado; os positivos exigiram objetivo e critério explícitos. Esta prova
cobre criação, não decomposição automática, execução ou conclusão da missão.
Contrato e recibos: `docs/NARA_CHAT_MISSION_START.md` e
`research/NARA_CHAT_MISSION_START_2026-12-03.md`.
O chat pode agora vincular uma tarefa executável à missão `running` da própria
sessão: `nara_mission_task_add` grava a intenção antes de chamar `kanban_create`
e registra o ID canônico. Um gate de dois turnos HTTP com modelo controlado
confirmou missão, tarefa real no Kanban e sessão de origem; repetição não
duplica eventos. Perfis inexistentes agora são recusados antes de criar a tarefa.
A seleção automática compara a tarefa com as funções declaradas pelos perfis
elegíveis e registra a justificativa junto à tarefa. Se a correspondência for
fraca ou ambígua, usa o perfil padrão do Kanban ou o perfil ativo elegível.
O gate com modelo controlado agora comprovou o dispatcher, o worker e a
verificação independente no mesmo perfil. Um gate posterior com provedor
controlado comprovou a execução entre dois perfis temporários: chat criou a
missão no perfil principal, o dispatcher iniciou um worker real no perfil
especialista, `write_file` e `kanban_complete` produziram recibos na missão de
origem, e o verificador independente confirmou o SHA-256 antes da conclusão.
A chave da tarefa congela o perfil dono; a admissão confere board, chave, ID e
assignee exatos. O limite de orçamento é recuperado do perfil dono e uma rota
sem contrato de custo continua bloqueada. A prova inicial cobriu um arquivo e
um modelo controlado. Um piloto posterior com `gpt-oss:120b-cloud` concluiu o
mesmo tipo de tarefa entre perfis após corrigir a condição circular do juiz de
objetivo: ele exigia que `kanban_complete` já tivesse terminado enquanto
decidia se a própria chamada podia terminar. O arquivo teve SHA-256 confirmado,
três recibos de efeito assentados e verificação independente `pass` antes de
`completed`. Houve uma execução real válida, não uma taxa de confiabilidade;
caminhos longos, falhas entre hosts e síntese autônoma de resultados livres
permanecem abertos. Detalhes:
`research/NARA_KANBAN_PRECOMMIT_JUDGE_2026-12-07.md`. Uma dica de
contexto orienta pedidos explícitos
de tarefa na missão ativa, sem mutação de estado. No ensaio com Ollama local,
o turno de tarefa concluiu, mas a criação anterior desviou objetivo e critérios
marcados como exatos. Para pedidos diretos `Crie/Inicie/Comece uma missão para X`,
o runtime agora entrega o texto original do turno à ferramenta e grava o escopo
do usuário em vez de aceitar expansões do modelo. O pedido vago anteriormente
bloqueado passou com `qwen3.5:4b` local e concordância entre HTTP, Mission Store,
goal, CLI e dashboard. O modelo precisou corrigir duas chamadas inválidas; o
caso explícito preservou objetivo e critério, mas o ensaio atingiu o limite de
tempo antes da resposta final. Outros formatos e a conclusão autônoma da missão
seguem abertos. Recibo: `research/NARA_CHAT_SCOPE_FIDELITY_2026-12-04.md`.
Para pedidos diretos com objetivo, critério explícito e ID durável de entrada,
o hook agora propõe a mesma ferramenta antes da inferência. O runtime aplica os
vetos, grant e validação do dispatcher; o resultado da missão entra no contexto
da resposta do modelo. Um gate `prompt.submit` com modelo HTTP controlado
confirmou um único registro após repetir o mesmo input. Vinte e seis testes
focados cobriram replay, veto e limites. Um ensaio local posterior com
`qwen3.5:4b` registrou a missão antes da primeira inferência e terminou a
resposta visível em 33,3 s com uma chamada; esse ensaio não chegou ao cartão.
Contrato:
`docs/NARA_CHAT_MISSION_START.md`.
Para uma tarefa de relatório escrita na sintaxe explícita com caminho POSIX
absoluto e conteúdo literal entre aspas, a mesma admissão antecipada chama
`nara_mission_task_add` na missão ativa. O gateway controlado confirmou cartão
canônico antes da primeira resposta do modelo, seleção do perfil `relatorios`
por função e replay sem duplicação. Trinta e um testes focados passaram. A
frase exploratória sem aspas continua no fluxo mediado pelo modelo; o worker
e a escrita do arquivo não foram exercitados nesse gate. Contrato:
`docs/NARA_CHAT_MISSION_START.md`.
Nesse ensaio com Qwen, o `goal_judge` auxiliar reteve o recibo do primeiro
turno mesmo após entregar a resposta visível; expirou em 60 s e iniciou retry.
O ensaio foi interrompido aos 140,28 s, sem segundo pedido. O gateway local
agora limita a fase do provider do avaliador a 8 s e só aplica veredito obtido
nesse prazo. Um gate com provedor controlado confirmou que o segundo pedido
entra e que um veredito tardio não altera o estado. Oito segundos podem ser
insuficientes para modelos locais lentos; o caminho Qwen após a correção ainda
não foi medido. Recibo: `research/NARA_LOCAL_GOAL_JUDGE_LATENCY_2026-12-04.md`.
Um gate posterior fechou o primeiro caso verificável de ponta a ponta: pedido
direto em português com um cartão e critério explícito de caminho absoluto e
SHA-256. O gateway/dispatcher executou o worker real em subprocesso, o
`write_file` gerou recibo no cartão canônico, e um verificador releu o arquivo
sem seguir symlinks, registrou observação, artefato JSON e concluiu o mesmo ID
de missão. Arquivo ausente, divergente, substituído por symlink e critério livre
mantiveram a missão aberta; uma falha de armazenamento e dois sweeps
concorrentes não duplicaram a conclusão. O modelo do chat foi roteirizado e o
artefato contém observação/hash, não uma cópia dos bytes. A conclusão geral de
missões e a síntese livre pelo LLM seguem abertas. Recibo:
`research/NARA_CHAT_FILE_COMPLETION_2026-12-04.md`.
Um ensaio com Qwen 4B local atravessou os dois turnos de chat, despachou um
worker real e executou `write_file`. O worker acrescentou uma quebra de linha
que o critério de hash não permitia e marcou o cartão `done`. A missão ficou
`running`, corretamente sem verificação. O hook do cartão agora recusa o
fechamento do único cartão quando o contrato de arquivo não foi satisfeito e
permite ao worker corrigir os bytes e tentar novamente; a verificação final
reobserva o arquivo. A correção passou em testes com worker real e provedor
roteirizado. Até esse ponto, ainda não havia ensaio de conclusão com LLM real
após a correção. Recibo: `research/NARA_QWEN_FILE_MISSION_2026-12-04.md`.
Em 07/12, uma repetição com `qwen3.5:4b` local concluiu o caso de arquivo:
chat criou missão e tarefa, worker gravou os bytes exatos, e um verificador
independente confirmou o SHA-256 e marcou a missão `completed` em 177,74 s.
É uma execução real da fixture determinística, sem medir confiabilidade
longitudinal ou síntese livre. Recibo:
`research/NARA_QWEN_FILE_MISSION_LIVE_2026-12-07.md`.
Essa trilha também revelou que o estado `completed` antecedia o assentamento
do recibo `kanban_complete`. O fechamento do caso de arquivo agora espera os
recibos pendentes ou incertos e é retomado depois do pós-hook confirmado.
Testes focados com worker real cobriram a gravação correta e a correção de
bytes. Uma repetição com Qwen local concluiu a missão em 158,56 s, com
`kanban_complete` confirmado antes de `completed`. Recibo:
`research/NARA_FILE_COMPLETION_SETTLEMENT_2026-12-07.md`.
Em um ensaio exploratório com `qwen3.5:4b` local, o modelo iniciou a missão
corretamente na primeira inferência, mas fez duas chamadas malformadas e onze
buscas de ferramentas sem avanço; o primeiro turno ainda estava aberto no
limite de 168 s. Não houve cartão nem conclusão. O runtime agora conta buscas
que não descobrem nomes novos, avisa as ferramentas já encontradas e encerra
uma rodada somente de buscas após o limite configurável (padrão cinco; zero
desativa). Testes com `AIAgent` roteirizado passaram; o efeito sobre Qwen real
ainda precisa de novo ensaio. Recibo:
`research/NARA_TOOL_SEARCH_STALL_2026-12-04.md`.
Contrato:
`docs/NARA_CHAT_MISSION_TASK.md`.
Antes da reivindicação no Kanban, o dispatcher consulta a missão do cartão
identificado como próprio do Mission Control. A leitura adia a tarefa se o
vínculo persistido ainda estiver incompleto, se o estado impedir despacho ou
se houver efeito pendente ou incerto. Na gravação local recuperável por
`write_file`, o runtime verifica o estado atual e registra a intenção na
mesma transação SQLite. Uma gravação cuja intenção venceu essa corrida pode
chegar ao arquivo depois de um cancelamento e requer conciliação se faltar o
resultado. A ativação do worker, a reserva de orçamento, os outros efeitos e
os agendadores externos ainda precisam de proteção própria. Recibo:
`research/NARA_RUNTIME_FILE_EFFECT_FENCE.md`.
A Nara Office do dashboard agora oferece **Retomar** e **Cancelar** pela API
local autenticada, usando a mesma projeção do Mission Store. Cada ação exige
versão esperada e ID idempotente; versões antigas recebem 409. Cancelar preserva
receipts pendentes ou desconhecidos e exibe aviso de reconciliação. O teste
vertical cobre API e estado persistido, não um clique visual nem uma tela
nativa do Electron. Recibo: `research/NARA_OFFICE_ACTION_GATE_2026-11-29.md`.
Dois turnos reais no chat HTTP do gateway, usando `qwen3.5:4b`, retomaram uma
missão criada no CLI com um único `mission.goal_bound`; goal, CLI e dashboard
mostraram a mesma identidade e os mesmos quatro eventos. O primeiro pedido
natural falhou; uma descrição bilíngue e contexto seletivo do plugin corrigiram
essa frase no ensaio seguinte. Isso demonstra roteamento guiado pelo plugin em
perfil local, não seleção sem auxílio, mensageiros externos ou Electron.
Recibo: `research/NARA_GATEWAY_TURN_CONTINUITY_2026-11-29.md`.
Um gate adicional atravessou o adaptador IRC de produção com dois ingressos
`PRIVMSG` por TCP loopback, duas instâncias reconstruídas do GatewayRunner,
turnos do agente e `nara_mission_resume`. A mesma missão, sessão, goal e quatro
eventos duraram entre as conexões; um único `mission.goal_bound` foi gravado.
Isso valida a superfície de mensagem local com modelo controlado, não uma conta
IRC externa. O gate seguinte matou e reiniciou dois processos distintos do gateway
com o mesmo perfil descartável; ambas as mensagens retomaram a mesma missão, sem
evento duplicado. Recibos: `research/NARA_IRC_MISSION_GATE_2026-11-29.md` e
`research/NARA_IRC_PROCESS_RESTART_GATE_2026-11-29.md`.
O adaptador Telegram também atravessou dois turnos e dois processos reais do
gateway com API de bot simulada em loopback. A missão, sessão, goal e quatro
eventos sobreviveram; o SQLite contém duas mensagens e dois resultados de
ferramenta coerentes. Isso ainda não comprova entrega pelo Telegram público.
Recibo: `research/NARA_TELEGRAM_MISSION_GATE_2026-11-29.md`.
A Nara Office agora também tem rota nativa no Electron com navegação lateral,
consulta por conexão/perfil e ações versionadas na mesma API. Um teste Playwright
abriu janela e gateway isolados, mostrou missão criada pela CLI, clicou em
**Retomar** e confirmou pela CLI a missão `running` com os três eventos
esperados. O gate integrado agora atravessa CLI → Electron → chat HTTP real do
gateway com modelo local controlado: `nara_mission_resume` vinculou a missão a
uma única sessão, persistiu o goal e não criou missão ou evento extra após
reiniciar o processo HTTP de teste e continuar o chat no mesmo ID. Isso
comprova o caminho de execução e essa recuperação local; por si só, não
mede a reconexão do daemon usado pela janela. Um gate separado matou esse
daemon local e observou outro PID com a mesma janela aberta. A Office releu
a missão alterada de `running` para `waiting`, sem duplicar sessão, goal,
missão ou evento. A queda ocorreu entre turnos concluídos; frames WebSocket
em voo, mensageiro externo e escolha espontânea pelo LLM seguem sem prova.
Recibos: `research/NARA_CLI_ELECTRON_GATEWAY_CONTINUITY_GATE_2026-11-29.md`,
`research/NARA_OFFICE_BACKEND_RECONNECT_GATE_2026-11-29.md` e
`research/NARA_OFFICE_NATIVE_DESKTOP_GATE_2026-11-29.md`.
Gates posteriores percorreram chat → dispatcher → worker em processos reais,
três efeitos confirmados, artefato e verificação independente no mesmo perfil.
Um SIGKILL após os efeitos e antes da verificação preservou uma única tentativa
após reiniciar o gateway. Outro SIGKILL entre a escrita do arquivo e o
pós-hook deixou recibo pendente; uma instância nova observou o SHA-256,
conciliou sem repetir a escrita e concluiu a missão. O housekeeping agora marca
`needs_input` para efeitos antigos não resolvidos, sem reexecutar ferramentas;
essa marcação segue a cadência existente e pode levar cerca de cinco minutos.
O gate cobre o arquivo local determinístico e janelas específicas, não toda
ferramenta ou transição possível.
No Electron, o Office abriu a trilha missão → tarefa/agente → turno → ferramenta
→ texto de artefato com ledger/recibo conferidos fora da tela. O painel também
mostra ações explícitas do Office na missão e novas atribuições após lease
expirado, separadas de retries de ferramenta/modelo. Na aba web do plugin,
missões em `needs_input` exibem recibos pendentes/desconhecidos e exigem
observação, método e referência antes de habilitar Retomar. O ensaio visual da
conciliação usou o bundle real em HTML mínimo com API da mesma origem; não
cobriu o shell Electron completo. Evidência de tarefa ainda não é atribuição
comprovada a um worker por si só. Para runs com board congelado, admissão
única e sessão coincidente, o Office agora restringe tool calls e artefatos
ao worker verificado; registros legados ambíguos continuam sem atribuição.
Um gate real com gateway e dispatcher confirmou esse vínculo. O Office também
conta somente conclusões de ferramenta com status `failed` no Experience
Ledger e mostra detalhes recentes limitados; isso não mede retries de modelo.
O Office também pode reatribuir uma tarefa de missão ainda não reivindicada
para um perfil já existente. A API confere o vínculo e o board congelado da
missão; o Kanban faz compare-and-swap do responsável, recusa tarefa ativa ou
terminal e persiste o evento `assigned`. A tela relê o responsável canônico.
O Office também oferece **Parar esta execução do agente** para uma tarefa ativa
com lease de missão, run identificado e processo local com fingerprint
verificado. A API autenticada confere missão, lease, tarefa e board congelado;
o Kanban bloqueia a tarefa, fecha somente aquele run e sinaliza o PID após
persistir o fence. Um teste com subprocesso real confirmou a parada e que
run ou fingerprint divergente não sinaliza o processo. Se o processo sobreviver,
o reaper de runs terminados retenta a finalização. Após confirmar a saída, o
próximo tick do dispatcher cancela o lease da missão e grava um evento de
reconciliação; uma queda entre as duas gravações permite repetir sem duplicar
o efeito. Um teste com subprocesso real cobriu esse caminho tardio e seu replay.
O Office permite reatribuir a tarefa bloqueada após confirmar a saída do
worker. O dispatcher mantém a tarefa bloqueada para revisão. A retomada
automática e a migração de um processo ativo permanecem pendentes.
O painel Office no navegador agora também expõe reatribuição de tarefas ainda
sem claim e parada de um run local ativo. Ambos usam os mesmos endpoints do
Desktop; a interface só mostra controles quando o estado canônico traz a
atribuição ou lease correspondente, e relê o estado após a resposta da API.
Operação e limites: `docs/NARA_OFFICE_WORKER_STOP.md`.
Recibo:
`research/NARA_OFFICE_RECONCILIATION_E2E_2026-12-03.md`.
No pacote macOS bundled de 02/12, um smoke com perfil descartável confirmou
o gateway iniciado pelo Electron, a recusa HTTP 401 sem token e a projeção
autenticada da mesma missão criada e depois alterada pelo CLI empacotado.
Esse gate não observou a navegação visual do pacote. Recibo:
`research/NARA_BUNDLED_MACOS_BUILD_2C3CF5A_2026-12-02.md`.
Em 03/12, uma instância descartável do mesmo pacote abriu `Nara Office` na
janela Electron. Uma missão criada pelo CLI apareceu no painel sem reiniciar a
janela; `Cancel` foi confirmado na interface e o CLI reabriu `cancelled` com
dois eventos. O perfil novo exigiu dispensar a apresentação inicial de provider;
nenhum modelo foi chamado. Recibo:
`research/NARA_BUNDLED_OFFICE_UI_2026-12-03.md`.
Em 07/12, um novo bundle macOS do commit `525eba1` foi compilado, verificado
por hash e instalado em `/Applications/Nara Agent 525eba1.app`. Um smoke no
app instalado confirmou CLI empacotada → gateway próprio → projeção autenticada
do Office, com criação e transição de missão no mesmo perfil temporário. A
janela abriu, mas a tela bloqueada impediu a conferência visual da navegação;
essa etapa permanece aberta. O bundle local não é assinado nem notarizado.
Recibo: `research/NARA_LOCAL_DESKTOP_PILOT_2026-12-07.md`.
Voz acústica, gateways de contas externas e frota remota não
são inferidos dessa promoção local e mantêm seus próprios gates.

O Experience Ledger local registra fatos de tool calls e LLM calls por missão, tarefa, agente,
sessão e turno, mantendo hash/tamanho no lugar do conteúdo integral. `nara mission ledger` reúne
essa telemetria com eventos, receipts, artefatos e verificações da autoridade canônica.
O hook `pre_api_request` também registra `llm.retry.started` quando o contador
de tentativa do runtime é positivo. O Office mostra a contagem da tarefa e,
quando a sessão do worker foi admitida de forma inequívoca, a contagem desse
worker. O evento prova entrada em outra tentativa da API, não sucesso do
envio ao provider nem todas as formas de recuperação.
O hook `api_request_error` registra separadamente `llm.request.failed` por
tentativa e o Office mostra a contagem da tarefa e da sessão do worker
inequivocamente admitida. O registro não inclui prompt, resposta ou mensagem
bruta de erro; tokens, custo e confirmação de envio permanecem desconhecidos.
Uma repetição do mesmo evento não duplica a contagem. Isso torna falhas
observáveis sem tratar a tentativa como uma resposta faturada.
Uma regressão de 04/12 reproduziu uma resposta medida que terminou por limite
de saída seguida por falha na tentativa de continuação: o ledger antes marcava
zero uso. O runtime agora registra os tokens da resposta recebida na rota de
origem antes de tentar a recuperação. O teste controlado confirmou persistência
após falha, soma sem duplicação na sessão retomada e custo desconhecido quando
o provider não envia métricas. O estudo pareado anterior não recebeu backfill;
seus recibos de transporte continuam sendo a fonte do consumo observado.
Detalhes: `research/NARA_FAILED_TURN_USAGE_2026-12-04.md`.
Um gate integrado reabriu o perfil e comparou hooks, recibos, artefato,
intervenção, árvore CLI, API autenticada do Office e diagnóstico de retenção.
Ele corrigiu a projeção de recibo `confirmed` e passou a distinguir custo
parcial de custo total, contando também ferramentas com status `failed`.
Esse teste usa callbacks reais, sem chamar novamente um provider ou abrir a
janela Electron; os gates dessas superfícies permanecem separados.

A ponte inicial da Fase 1B também está `verified` por testes: o wake da CLI consulta a missão ativa
antes de abrir sessão nova; wake, transcrição e barge-in entram como eventos da mesma missão sem
persistir o texto integral; os estados de presença têm contrato único. A bancada em
`evals/voice_presence/` mede áudio PCM16 real e recusa promoção com amostra insuficiente. O detector
acústico “Ei, Nara” continua deliberadamente não promovido até receber o conjunto PT-BR definido na
seção 22 e passar o benchmark no hardware real. O relatório de bancada v2 contabiliza todos os
disparos separados e a duração de áudio negativo efetivamente processada; a promoção requer
100 amostras positivas, 8 horas negativas, detecção de pelo menos 95% e até 1 falso disparo.
Os hooks de transcrição e presença agora preservam o horário original ao
receber novamente o mesmo `request_id` após reabrir a missão; payload alterado
continua em conflito. Isso cobre replay de transporte com ID estável, não a
captura de áudio da CLI sem esse ID nem o fluxo completo STT–LLM–TTS.
Uma bancada opt-in macOS fez áudio sintético pt-BR passar por STT local,
`NaraCLI`/`AIAgent` com Ollama e TTS em WAV na mesma sessão e missão, com wake
injetado. O primeiro e o terceiro ensaios terminaram; um ensaio intermediário
teve falha transitória de conexão com o modelo. A reprodução de TTS agora
emite presença `speaking` e `followup` por hook nas rotas batch e streaming;
os callbacks passaram em testes direcionados. O gate sintético agora exige
`speaking` seguido de `followup` na mesma sessão/requisição e confere os dois
eventos em ordem no log da missão; antes podia sinalizar verde sem esses estados.
O gate reforçado passou uma vez de ponta a ponta com Qwen 3.5 4B local,
STT e TTS em WAV sintéticos. Faltam repetibilidade e prova com dispositivos
reais. Recibo: `research/NARA_VOICE_PRESENCE_GATE_INTEGRITY_2026-12-04.md`.
Faltam wake acústico,
microfone, alto-falante, interrupção e repetibilidade. Recibo:
`research/NARA_VOICE_LOCAL_GATE_2026-12-03.md`.
Um baseline offline de ASR com duas vozes sintéticas pt-BR e faster-whisper
Small reconheceu 1/4 frases positivas e 0/8 controles negativos; as duas
frases isoladas falharam. É diagnóstico de transcrição em arquivos, não
benchmark do detector contínuo. Recibo:
`research/NARA_SYNTHETIC_ASR_AND_ZIP_BRIEF_GATE_2026-11-29.md`.
Um classificador acústico experimental treinado com três vozes sintéticas foi
convertido em TFLite e executado pelo motor openWakeWord da Nara. Em duas vozes
sintéticas reservadas detectou 2/4 positivos e disparou em 1/8 negativos;
permanece desativado. A prova humana e o gate do hardware continuam pendentes.
Recibo: `research/NARA_SYNTHETIC_WAKE_TRAINING_GATE_2026-11-29.md`.
O coletor opt-in `evals/voice_presence/dataset.py` agora grava somente por
comando explícito ou importa WAV real para um catálogo privado fora do checkout.
Ele valida PCM16/16 kHz, integridade, duplicatas e separação por pessoa/sessão,
rejeita áudio sintético no holdout e exporta o manifesto do benchmark. Nenhum
microfone foi aberto neste gate. Um treinador experimental agora aceita apenas
clipes reais de desenvolvimento auditados e anotados, sem ajustar o modelo com
áudio do holdout. Ainda faltam as gravações reais PT-BR, a execução desse treino,
o modelo acústico validado e sua medição. Instruções: `evals/voice_presence/DATASET.md`.
O adapter Porcupine aceita agora um `.ppn` personalizado junto do `.pv` de
português e verifica a presença dos arquivos antes de marcar o wake como
disponível. É um caminho opcional para um detector futuro; nenhum modelo
“Ei, Nara” foi gerado ou aprovado, e o gate acústico permanece aberto.
No piloto local de 07/12, o STT `small` e o TTS Edge em pt-BR funcionaram com
áudio sintético. A frase padrão com vírgula não gerava tokens no Sherpa;
essa preparação foi corrigida, mas o replay acústico ainda teve zero
detecções. O wake permanece desligado no perfil local, e a voz sob acionamento
explícito é o caminho do piloto. Recibo:
`research/NARA_LOCAL_VOICE_PILOT_2026-12-07.md`.

O primeiro incremento executável da Fase 2 está `verified`. O provedor
`nara_temporal` foi mantido como extensão instalável independente, respeitando o limite do runtime
que fecha `plugins/memory/` para novos provedores internos. Ele persiste as cinco camadas, fonte,
validade, correções, candidatos e recibos de recuperação em SQLite por perfil. A recuperação atual é
um baseline lexical explicável e uma busca híbrida local opcional com `embeddinggemma`,
testada em bancada sintética PT-BR reservada. O resultado não demonstra qualidade geral em
tarefas reais variadas. O Learning Lab extrai procedimentos apenas de missões concluídas com prova
independente, separa desenvolvimento de holdout, materializa skills nativas somente depois de ganho
sem regressão e faz rollback sem apagar a evidência.
Uma missão real de arquivo que escreveu bytes incorretos e depois os corrigiu
agora gera automaticamente uma candidata procedural inativa quando o SHA-256
final é confirmado por verificador independente. A lição abstrai o caminho e
os bytes da tarefa; uma escrita única ou um recibo genérico sem reparo não
gera essa candidata. O teste vertical percorreu chat, Kanban, worker,
verificação e consolidação. Ganho em tarefa nova e promoção continuam abertos.
Recibo: `research/NARA_VERIFIED_FILE_REPAIR_LEARNING_2026-12-07.md`.
Um ensaio real preliminar de transferência, congelado antes da execução,
comparou `qwen3.5:4b` sem e com o texto dessa lição em um TSV novo com CRLF.
A candidata produziu os bytes corretos; ambas as variantes atingiram o teto
de cinco chamadas e tiveram nota final zero pelo critério pré-registrado.
Não houve ganho de tarefa concluída nem promoção. O ensaio não usou ainda a
skill nativa ou uma missão Kanban nova. Recibo:
`research/NARA_FILE_REPAIR_TRANSFER_V1_2026-12-07.md`.
Dois casos novos, pré-registrados com seis chamadas, mediram a mesma lição
textual no CLI. No v2, ambas as variantes gravaram os bytes corretos, mas
somente a variante com a lição concluiu o turno (nota 0→1). Com a ordem
invertida no v3, ambas concluíram (1→1). O sinal de eficiência não foi
reproduzido; nenhuma skill foi promovida. Avaliação pela candidata canônica e
missões variadas continuam abertas. Recibo:
`research/NARA_FILE_REPAIR_TRANSFER_V2_V3_2026-12-07.md`.
Um caso reservado posterior avaliou a candidata canônica com o carregador
nativo `--skills` e o `LearningLab`, após congelar plano e avaliador. A
baseline concluiu um CSV exato (nota 1); com a skill, o modelo escreveu em um
caminho relativo errado e não concluiu no prazo. O avaliador v1 atribuiu nota
0 ao timeout sem resultado terminal; a auditoria posterior corrigiu esse
resultado para **sem nota**, pois não prova uma regressão de tarefa concluída.
A promoção continuou recusada e a candidata permaneceu inativa. A lacuna
criada a partir da nota incorreta foi retirada da fila automática. Ainda não
há ganho demonstrado dessa lição. Recibo:
`research/NARA_FILE_REPAIR_NATIVE_TRANSFER_V1_2026-12-07.md`.
Uma prova diagnóstica v4 pré-registrada usou `glm-5.4:cloud` via Ollama local,
perfil descartável e um arquivo UTF-8 em pasta nova. A primeira tentativa
parou antes da inferência por ambiente incompleto e recebeu `unscored`; o
runner foi corrigido sem alterar o plano. Na repetição, baseline e variante
com procedimento textual concluíram o arquivo exato (1→1). Não houve ganho
nem promoção; o caso revelado não será reutilizado como prova reservada.
Recibo: `research/NARA_FILE_REPAIR_CLOUD_V4_2026-12-07.md`.
Uma prova adicional usou o CLI real, dois clientes HTTP autenticados e reinício
do gateway para recuperar o fato corrigido, o original e sua fonte em outro
processo. Isso comprova continuidade dessa rota, sem medir qualidade geral de
recuperação por LLM ou compactação reversível entre sessões.
Em uma bancada separada com `qwen3.5:4b` no Ollama local, três fatos sintéticos
passaram por processos novos: 3/3 respostas exatas com memória, 0/3 sem memória,
e 3/3 com recibo e origem. A correção temporal foi respeitada. A pergunta sem
resposta recuperou duas memórias irrelevantes, embora a resposta tenha sido
`DESCONHECIDO`; a precisão da recuperação falhou nesse caso. A bancada usa o
provedor real de memória, mas não o loop completo do agente ou gateway e não
estabelece ganho geral. Recibo:
`research/NARA_GATE4_LOCAL_LLM_TRANSFER_2026-12-03.md`.
Uma correção posterior rejeitou memórias com identificador de registro
divergente antes do ranking. A consulta negativa passou de dois registros
irrelevantes a zero; as três respostas positivas e a correção temporal
continuaram exatas no Ollama local. O ajuste cobre identificadores
alfanuméricos com hífen, sem provar precisão geral. Recibo:
`research/NARA_GATE4_RETRIEVAL_PRECISION_2026-12-03.md`.
Uma prova posterior atravessou o `NaraCLI.chat`, gateway e `AIAgent` com Ollama
local em sessões/processos distintos. A missão de origem teve artefato e
verificação independente; a nova sessão recebeu o fato e o recibo na mensagem
enviada à API e respondeu `AZUL-617`. Um perfil vazio com a mesma pergunta
respondeu `DESCONHECIDO` sem recibo. O gate cobre um fato sintético e uma
pergunta por condição, sem medir qualidade geral ou compactação sob carga.
Recibo: `research/NARA_GATE4_AGENT_TRANSFER_2026-12-03.md`.
O `session_search` também passou a recuperar o texto original de um resultado
arquivado em páginas de até 4.000 caracteres. Um teste pela ferramenta
registrada reencontrou o mesmo ID e reconstruiu o conteúdo exato após três
compactações e reabertura do SQLite, sem expor o detalhe no contexto ativo.
Uma prova de missão adicionada depois detectou que o caminho inline do
`AIAgent` descartava `content_offset`; a segunda página ficava inacessível
apesar de a ferramenta registrada aceitá-la. Após a correção, um processo
compactou 36 trocas em três ciclos, outro retomou o `AIAgent`, buscou o dado
arquivado na página 2, escreveu o arquivo e vinculou turno, recibo e artefato
verificado antes de concluir a missão. O modelo foi roteirizado e o teste
registrou o artefato pela API do Mission Control; ainda faltavam decisão do LLM
real nessa rota, qualidade em tarefas variadas e associação automática de
entregas sem a orquestração da fixture. Recibo:
`research/NARA_COMPACTED_MISSION_MEMORY_GATE_2026-12-04.md`.
Em 06/12, um caso novo e pré-registrado com `gpt-oss:120b-cloud` comprovou a
decisão do modelo: busca, paginação em offset 4000, escrita do código arquivado,
leitura do arquivo e resposta final. O arquivo, o recibo, o artefato e a missão
passaram na verificação independente após reinício de processo. O primeiro
caso ficou parcial por teto de chamadas; o segundo consumiu seis chamadas,
74.227 tokens de entrada e 588 de saída informados pelo Ollama. O resumo do
compressor foi roteirizado e o runner associou o artefato, portanto qualidade
geral, resumo gerado pelo LLM e associação automática seguem abertos. Recibos
e limites: `research/NARA_GATE4_REAL_COMPACTION_2026-12-06.md`.

A ferramenta `nara_memory_correct` agora preserva o escopo do fato original ao propor
correção. Um teste de regressão reproduziu a falha em `project:nara`; após o ajuste,
a candidata mantém esse escopo, exige promoção separada e conserva o histórico.
Isso prova a correção local pelo agente, não a qualidade factual da nova afirmação.
Recibo: `research/NARA_MEMORY_SCOPE_CORRECTION_2026-11-29.md`.

O gateway revisa periodicamente missões concluídas com prova e propõe de forma idempotente
candidatas procedimentais inativas. O CLI permite executar a consolidação imediatamente e
avaliar a transferência com um executável congelado, casos reservados e artefatos verificáveis
antes da promoção. Deduplicação e correção semântica entre experiências diversas ainda exigem
avaliação adicional.
Uma transferência reservada reprovada pelo CLI agora verifica o avaliador e
seus artefatos, arquiva o resultado por hash e abre uma lacuna no System
Competence Registry. `learn-gap` recupera o vínculo após falha de gravação sem
repetir as inferências; `gap-list` expõe a lacuna para um novo plano de estudo.
O protocolo de estudo ainda precisa ser fornecido ou configurado, e uma nova
candidata só pode usar casos de desenvolvimento e holdout inéditos.

O comando `nara mission learn-media-study` agora usa o modelo configurado para
redigir uma candidata a partir de fonte arquivada e objetivo, pela rota auxiliar
`nara_media_study`. Ele preserva pedido, resposta, uso de tokens e procedência,
aceita descarte explícito e não ativa habilidades. O primeiro ensaio com modelo
local real produziu uma proposta inválida (dez passos, oito citações e uma
citação alterada), que foi rejeitada antes da avaliação. Isso valida a integração
e a rejeição, não a competência de autoria autônoma; ver
`research/NARA_MODEL_MEDIA_STUDY_2026-11-26.md`.

O protocolo seguinte vincula cada passo a um trecho numerado e anexa a citação
literal pelo runtime. O modelo local gerou sete passos sem edição humana; três
casos novos melhoraram de 0 para 0,5, mas erraram a disposição dos rótulos. A
candidata ficou inativa. A avaliação agora permite declarar nota mínima por
caso (`--minimum-candidate-score`), conferida novamente na promoção. O ganho
parcial não atende ao critério de acerto completo desse ensaio; ver
`research/NARA_MODEL_STUDY_SPANS_2026-11-26.md`.

Um cliente Codex CLI real conectou-se por MCP autenticado em loopback ao
Nara Memory Gateway isolado. `memory_search`, `memory_get` e `memory_receipt`
retornaram o mesmo fato e recibo reabertos no armazenamento canônico. Isso
prova esta integração local com Codex; outros clientes e ambientes remotos
ainda exigem seus próprios gates. Recibo:
`research/NARA_CODEX_MEMORY_CLIENT_GATE_2026-11-29.md`.

A recuperação atual também reúne conteúdos exatamente idênticos dentro da mesma camada e escopo,
mantendo os IDs das fontes originais no recibo. Após uma correção explícita, cópias idênticas do
texto substituído deixam de aparecer como fatos atuais; o histórico continua consultável.
Paráfrases e conflitos entre fontes não são mesclados por esse mecanismo.

A fixture `phase2-learning-transfer-v1` atravessa a demonstração prioritária: a missão A sofre uma
queda real após o efeito, reconstrói e verifica; uma candidata é extraída; três casos reservados
medem `0,5` de ganho médio sobre o baseline sem regressão; a skill é promovida; uma sessão nova
recupera a lição e conclui uma missão B diferente; por fim uma correção temporal substitui o fato
atual e conserva o original no histórico. Isso verifica o caminho integrado determinístico, mas não
substitui a futura bancada estatística com modelos e tarefas reais variadas.

O primeiro incremento da Fase 3 também está `verified`. O System Competence Registry é separado do
catálogo de modelos e mede a combinação versionada de skill, template, modelo, ferramentas e
ambiente. Falhas observadas pelos hooks de ferramentas e pelo supervisor geram lacunas duráveis e
priorizadas; troca de ambiente ou combinação volta a competência para `untested` e mostra a prova
anterior apenas como `outdated`. Planos de estudo exigem fonte e versão, reservam desenvolvimento e
holdout sem interseção e recusam promoção sem artefato verificável.

A fixture `phase3-competence-study-v1` começa com uma falha real: o baseline de ZIP encontra apenas
o arquivo da raiz e perde um membro aninhado. O artefato da falha abre a lacuna; exercícios separados
validam o novo procedimento; três archives reservados medem ganho médio positivo sem regressão; uma
missão de prova conserva os hashes e somente então resolve a lacuna e registra competência
demonstrada. A infraestrutura está ligada ao runtime e às ferramentas `nara_competence_status` e
`nara_gap_record`. A geração autônoma da candidata por pesquisa/modelo real ainda precisa atravessar
essa mesma bancada antes de a Fase 3 receber `operational`.

A pesquisa de fontes agora tem consumidor registrado em `nara mission study-research`: usa as
ferramentas web configuradas, filtra os domínios escolhidos e arquiva resultados, texto extraído e
hashes na missão. Uma consulta real, sem credenciais, encontrou a documentação oficial de `zipapp`
do Python; seus três artefatos e a projeção de eventos foram reabertos e verificados. Isso demonstra
busca e aquisição, não competência aprendida.

Novos estudos com várias fontes comparam o material pelo objetivo antes de escolher o que estudar.
O slot de modelo `nara_source_selection` registra razões, limitações e trechos exatos de cada fonte;
a escolha e o consumo informado ficam em artefatos e sobrevivem ao reinício. Uma resposta inválida
ou que não encontre material útil interrompe o estudo sem escolher silenciosamente o primeiro
resultado. Com uma única fonte, o recibo informa que não houve comparação. Essa avaliação é um
julgamento de relevância pelo modelo, não prova de veracidade das fontes ou de competência aprendida.
O ensaio real e os testes estão em `research/NARA_SOURCE_COMPARISON_2026-11-26.md`.

`study-enqueue`, `study-work` e `study-jobs` conectam pesquisa, prática e prova à fila de missões.
Com `study_background` habilitado e um protocolo por categoria, o gateway acorda um worker por
perfil, respeita prioridade e limites e retoma trabalho confirmado sem bloquear a manutenção.
Os protocolos fornecidos são congelados antes da pesquisa; lacunas sem protocolo continuam abertas.
O modo opcional `curriculum` também congela o contrato e os verificadores antes da pesquisa, mas
permite que o modelo gere perguntas, respostas e exercícios depois de ler a fonte escolhida. Um
validador executável da categoria confere o material antes de congelar os casos de prática,
transferência e canário. Grupos declarados não atravessam esses conjuntos; somente explicação e
perguntas entram no contexto de estudo. Testes verticais verificam o gateway, rejeição de gabarito
incorreto, isolamento e retomada sem chamadas duplicadas. Isso implementa geração de exercícios
para categorias com verificador configurado; não gera nem valida sozinho verificadores para
qualquer domínio. A validação semântica geral das provas, a verificação factual de divergências
entre fontes e o ganho longitudinal com modelos reais continuam pendentes. Detalhes e limites:
`docs/NARA_LEARNING_EVALUATION.md` e `research/NARA_AUTOMATIC_SOURCE_STUDY_2026-11-26.md`.

O catálogo `study-oracles` agora inclui a família `zip-manifest`: calibra acertos e erros
conhecidos sobre arquivos ZIP reais e exporta um protocolo de pesquisa e currículo. A prova
executa a própria CLI da Nara com terminal e verifica o arquivo de resultado. Perguntas ficam
restritas a fatos verificáveis da API Python; os três conjuntos exigem estruturas diferentes.
Isso fornece um verificador concreto para essa categoria, sem estabelecer aprendizado geral
ou ganho com modelo real apenas pela calibração. Ensaios reais já exercitaram aquisição,
abstenção por fonte inadequada e terminal, mas ainda não demonstraram melhoria: a comparação
de fontes atingiu o prazo do modelo local e o teste de terminal esgotou o limite de turnos.
Os resultados e correções estão em `research/NARA_CALIBRATED_ZIP_STUDY_2026-11-27.md`;
o protocolo v5 agora limita o contexto por trechos originais, com IDs e posições preservados,
e mantém o mesmo limite após reinício. Uma nova execução real concluiu a comparação de fontes
e gerou perguntas, mas os dados dos exercícios vieram em JSON inválido e foram rejeitados
antes da prática. Detalhes: `research/NARA_BOUNDED_SOURCE_CONTEXT_2026-11-27.md`.
O protocolo v6 agora congela um contrato tipado para os dados dos exercícios. Um ensaio real
produziu três objetos válidos, mas repetiu o mesmo grupo entre prática, transferência e canário;
o pacote foi rejeitado antes do aprendizado. Evidências:
`research/NARA_TYPED_STUDY_PAYLOADS_2026-11-27.md`.
O protocolo v7 agora corrige currículos rejeitados com feedback, limite congelado de até três
gerações e histórico verificado após reinício. O verificador independente e o aluno não recebem
esse histórico. No ensaio real, o modelo de 4B fez três propostas, mas manteve o conflito de grupos;
nenhuma skill foi ativada. Outro ensaio com raciocínio solicitado em `low` atingiu timeout de geração.
A próxima pendência é calibrar qualidade e latência das rotas de currículo com fontes congeladas,
seguida de currículo aprovado e prova real de transferência e ganho. Detalhes:
`research/NARA_CURRICULUM_CORRECTION_2026-11-27.md`.
A comparação controlada com a mesma fonte agora foi executada: uma geração por rota,
`qwen3.5:4b` e `llama3.2:3b`, usando os validadores de produção congelados. Ambas passaram na
estrutura, mas falharam no contrato didático; não houve aprendizado nem ativação de skill.
Isso calibra o caminho de medição, sem estabelecer superioridade estatística ou encerrar a
pendência de currículo aprovado. Evidências: `research/NARA_CURRICULUM_MODEL_COMPARISON_2026-11-27.md`.
O protocolo v8 permite selecionar a explicação por ID de trecho; o runtime recupera o texto
original e restringe o enunciado das perguntas ao contrato congelado. O validador ZIP identifica
qual pergunta e citação precisam de correção, sem alterar os critérios de aprovação. Dois novos
ensaios reais ainda não chegaram ao aprendizado: um falhou em citações sem suporte na extração
recebida; outro repetiu grupos entre as divisões. Fonte completa e geração confiável continuam
pendentes. Detalhes: `research/NARA_SOURCE_REFERENCE_TEACHING_2026-11-27.md`.
Uma comparação posterior com a mesma requisição congelada mediu o modelo de 4B e uma rota
local instalada de 27B. O 4B repetiu grupos entre conjuntos; a rota maior atingiu 120 segundos,
acionou fallback para 4B e foi corretamente registrada como troca de rota, sem atribuir a
resposta ao modelo solicitado. Ainda não há resultado válido de qualidade para essa rota maior
nem ganho de aprendizado. Evidências: `research/NARA_LARGE_LOCAL_CURRICULUM_PROBE_2026-11-27.md`.

Em nova medição opt-in do 27B local, a bancada congelou até 300 s para a chamada
sem alterar o oráculo nem a nota. Com teto de 8.192 tokens, a rota excedeu o
prazo sem resposta. Com teto de 1.536, gerou 553 tokens em 203 s, mas a missão
da bancada encontrou um bug no limite do avaliador; o teste o reproduziu e
o código agora mantém 120 s para o grader separadamente. A resposta arquivada
foi graduada offline pelo verificador congelado, sem nova inferência: nota 0
porque uma pergunta sobre `is_dir` não tinha suporte no trecho citado. Não
houve currículo aprovado, prática, transferência ou skill promovida. Recibo:
`research/NARA_CURRICULUM_27B_BUDGET_GATE_2026-11-29.md`.

A publicação de skills avaliadas agora suporta repetição e recuperação após queda do processo.
A prova continua válida após mudanças de status; arquivos editados não são sobrescritos, e o
rollback retira a skill da descoberta do runtime antes de rejeitar sua memória. Testes com
processos encerrados verificam três pontos de interrupção. A fila de estudo agora possui consumidor
opcional de admissão automática: o protocolo `skill_admission` congela de um a cinco casos novos,
separados da prática e da prova de transferência, antes da pesquisa. O worker compara baseline e
skill nativa em perfis temporários, exige ganho positivo e acerto mínimo, publica exatamente os
bytes aprovados e confirma memória e variante ativa. `study-rollback` retira a skill e restaura a
variante anterior. Interrupções com execução desconhecida exigem reconciliação; resultados
confirmados são reutilizados. Os testes verticais cobrem o gateway em segundo plano e três quedas
reais de processo. São provas de integração com avaliadores preparados, não de ganho geral com LLM
real. Sem `skill_admission`, o estudo continua produzindo candidatas inativas.
Um gate pelo gateway em segundo plano observou candidata, holdout, canário,
ativação e rollback automático quando a verificação terminal detectou conflito.
O estado passou por `active` antes de `rolled_back`, com memória e variante
restauradas.
O monitor de regressão da admissão ativa usa o `skill_view` concluído no
runtime para vincular hash e variante da skill à missão. Em cada rodada do
worker de estudo no gateway, examina até 100 missões falhadas e só retira a
skill após duas missões distintas com verificações independentes posteriores
ao carregamento, método `native-skill-outcome`, artefato com hash/variante
explícitos e até cinco evidências íntegras de 1 MB por falha.
O diagnóstico e as referências dos verificadores aparecem em `study-jobs`;
repetir a rodada após rollback não repete a retirada. O gate com perfil
descartável percorreu publicação, duas falhas verificadas, retirada da skill,
rejeição da memória e restauração da variante anterior. Carregar instruções
não prova sozinho que elas causaram uma falha: o verificador precisa atribuir
explicitamente o resultado à variante, missões com várias skills observadas
são excluídas, e ainda falta medir regressões reais em uso amplo.
O comando `nara mission verify-native-skill` e a ferramenta publicada
`nara_native_skill_verify` produzem essa prova para
saídas determinísticas: a missão congela um artefato de oráculo já concluído e
verificado independentemente; após `skill_view`, o worker anexa o resultado,
e outro verificador compara os bytes. A evidência com hash/variante é gerada
pelo verificador e o monitor refaz a comparação, recusando metadados forjados.
Um teste do handler publicado percorreu PASS, ausência de skill e duas falhas que acionaram
rollback sem duplicar eventos no replay. O gateway também verifica
automaticamente o resultado real de uma ferramenta congelada no contrato da
missão, após seu recibo confirmado, e faz rollback na segunda missão distinta
com falha. Isso exige oráculo explícito e não resolve verificação semântica
automática de tarefas abertas. O verificador automático é um serviço
determinístico do gateway, não um subagente LLM. Contrato:
`docs/NARA_NATIVE_SKILL_OUTCOME.md`.

Em 28 de novembro, o estudo ZIP com `qwen3.5:4b` passou por pesquisa, currículo,
prática e comparação nativa reservada em perfis temporários. Dois ensaios completos
produziram empate entre baseline e candidata (0/0 e 1/1) no caso novo, portanto
nenhuma skill foi promovida. A prática agora exige diretório explícito e membro
aninhado, e o limite determinístico de turnos recebe nota apenas pelo artefato
real com trace completo; timeout ou execução incerta seguem sem nota. Isso demonstra
o caminho de medição e recusa correta de promoção sem ganho, mas não comprova
aprendizado autônomo com modelo real. Evidências:
`research/NARA_ZIP_NATIVE_JSON_AND_TRANSFER_2026-11-28.md`.

A bancada nativa de 29/11/2026 converteu três falhas ZIP auditadas de
`qwen3.5:4b` em três lacunas abertas de competência num perfil isolado, cada
uma ligada aos seus arquivos de evidência. Tentativas sem nota não entram e
reimportar não duplica lacunas. Isso conecta a medição à fila de estudo, sem
observar competência nem iniciar aprendizado ou promover skill no perfil
normal. Um ciclo de estudo isolado obteve fonte oficial, gerou candidata
e acertou a prática, mas o baseline reservado excedeu 110 s sem nota; não há
ganho mensurável nem promoção. Recibos:
`research/NARA_NATIVE_BENCHMARK_GAPS_2026-11-29.md` e
`research/NARA_ZIP_STUDY_ISOLATED_2026-11-29.md`.

Uma nova execução descartável encontrou um bloqueio real de extração: o
DuckDuckGo detectado para busca era reutilizado como extrator, embora não
extraia URLs. O roteamento agora escolhe o provedor próprio da extração na
ausência de seleção explícita e mantém erro para seleção incompatível.
Duas fontes passaram a ser obtidas; a comparação de duas fontes excedeu o
prazo. Com uma fonte oficial, o Ollama 4B gerou três currículos, todos
rejeitados pelo validador ZIP congelado. Não houve holdout nem promoção.
Evidência: `research/evidence/NARA_ZIP_EXTRACT_ROUTING_2026-11-29.json`.
Um enunciado experimental posterior melhorou um requisito formal, mas repetiu
a topologia dos grupos nos três currículos de um estudo completo. O comparador
curto empatou 1/1 com a versão anterior e não previu a rejeição. O ajuste foi
descartado, sem avaliar transferência ou promover skill. Recibo:
`research/NARA_SYNTHETIC_ASR_AND_ZIP_BRIEF_GATE_2026-11-29.md`.
Um compilador experimental de casos estruturais também foi rejeitado no ciclo
real: o modelo gerou 3/2/3 casos por divisão quando o contrato congelado exige
1/1/1. O patch ficou fora da main; não houve transferência nem skill ativada.
Recibo: `research/NARA_NEGATIVE_LEARNING_TEAM_GATES_2026-11-29.md`.
Uma correção versionada selecionou deterministicamente uma semente válida por
divisão e construiu ZIPs estruturalmente distintos; o hash do compilador fica
no brief congelado. No estudo real, o currículo foi aceito e chegou ao holdout:
baseline 1/1, candidata 1/1, ganho zero. A skill permaneceu inativa.
Recibo: `research/NARA_ZIP_COMPILER_V6_GATE_2026-11-29.md`.
Um painel ZIP humano pré-registrado, separado do currículo gerado, mediu ganho
em quatro casos reservados: baseline 2/4, candidata 4/4, sem regressões.
A execução não teve canário nem admissão nativa de skill; valida benefício
nesse painel, sem promover aprendizado autônomo. Recibo:
`research/NARA_ZIP_PANEL_V7_GATE_2026-11-29.md`.
Um ensaio novo com `qwen3.5:4b` repetiu o ganho de transferência em painel
reservado (baseline 2/4, candidata 4/4), mas o canário nativo disjunto
encontrou regressão em um dos três casos: baseline 2/3, skill 2/3, ganho zero.
O gate rejeitou a skill, que permaneceu inativa. O perfil normal não foi usado;
o próximo experimento exige um painel v2 independente antes da geração.
Recibo: `research/NARA_ZIP_NATIVE_CANARY_V1_GATE_2026-11-29.md`.
O experimento v2 congelou casos ZIP novos e acrescentou preflight do
procedimento, seguido de dois arquivos de prática que verificam o
`manifest.json` real. A primeira candidata passou no preflight, mas
marcou 1/2 na prática: um arquivo escreveu prefixos `zipfile://` em
`files`. A segunda geração repetiu os mesmos passos; o estudo terminou
`no_change`, sem transferência, canário ou skill ativa. Recibo:
`research/NARA_ZIP_NATIVE_CANARY_V2_GATE_2026-11-29.md`.
O painel v3 foi congelado antes de nova inferência. A candidata passou
2/2 exercícios de prática e superou o baseline no primeiro caso reservado,
mas a próxima execução parou com `pending_tool_result`; a transferência ficou
incompleta e nenhum canário rodou. O resultado não admite a skill. Uma
reprodução independente encontrou uma colisão no finalizador quando o limite
de iterações termina após resultado de ferramenta e o resumo vem vazio; a
correção preserva `max_iterations_reached` e fecha o transcript. Os dados do
ensaio não provam que essa foi a única causa da falha v3, nem regraduam o
caso interrompido. Recibo: `research/NARA_ZIP_NATIVE_CANARY_V3_GATE_2026-11-29.md`.
O painel ZIP v4 também foi congelado antes da inferência. A primeira
candidata passou no preflight, mas marcou 1/2 na prática ao escrever objetos
em `files` onde o contrato exige nomes literais; a segunda geração repetiu
os passos e terminou `no_change`. Transferência e canário não começaram,
sem skill ativa. A configuração local possui apenas Ollama/Qwen 4B como
rota selecionada; os ensaios seguintes exigem mudança de capacidade ou
hipótese, não repetição do mesmo painel. Recibo:
`research/NARA_ZIP_NATIVE_CANARY_V4_GATE_2026-11-29.md`.
O gerador de estudo agora recebe também um diagnóstico de tipos derivado
somente da prática abaixo do mínimo, como `array<object>` versus
`array<string>`, com limite de tamanho e rejeição de IDs reservados. Um teste
vertical mostrou revisão, nova prática e entrada no holdout sintético;
isso ainda não demonstra que o Qwen 4B corrigirá o ZIP real. Detalhes:
`research/NARA_TYPED_DEVELOPMENT_FEEDBACK_2026-11-29.md`.

Em 30/11, `study-oracle-prepare zip-manifest-docker` passou a exportar uma
nova bancada local macOS sobre a instância Colima `nara-eval`. A imagem é
fixada por digest; o terminal real do AIAgent executa em contêiner descartável,
sem rede, perfil do usuário ou diretórios do host montados. A inferência usa o
endpoint HTTP local fora do contêiner. O supervisor envia o ZIP e coleta o
manifesto por meio do daemon Docker; a correção é calculada no host por código
confiável. Baseline e candidata têm os mesmos seis turnos e 105 segundos de
orçamento do agente. Os avaliadores e painéis ZIP históricos permanecem iguais.
Um modelo HTTP controlado completou a tarefa pelo terminal real e recebeu nota
1,0; um timeout controlado confirmou a remoção do contêiner. A tentativa Qwen
excedeu o prazo e ficou sem nota. A nova bancada não mediu transferência,
canário nativo nem ganho de aprendizado e não promoveu skill. Requer Docker,
imagem e VM local previamente preparados; não comprova instalação em VPS.
Recibo e limites: `research/NARA_ZIP_DOCKER_EXECUTOR_2026-11-30.md`.
Um painel v9 novo com entradas ZIP de nomes duplicados foi pré-registrado após
duas falhas de desenvolvimento reproduzíveis do `qwen3.5:4b` no total de bytes.
A candidata nativa inativa marcou 1/1 na prática. O baseline da primeira
transferência reservada terminou sem nota por timeout do supervisor Docker;
o braço candidato e o canário não rodaram. Não há ganho demonstrado nem skill
ativa. A primeira tentativa de avaliação falhou em uma comparação de
serialização antes de pontuar; apenas essa normalização foi corrigida, com
recibo preservado e sem alterar painel, oráculo ou candidata. Recibos:
`research/NARA_ZIP_NATIVE_V9_PREREGISTRATION_2026-12-04.md` e
`research/NARA_ZIP_NATIVE_V9_OUTCOME_2026-12-04.md`.
O painel ZIP v10 foi congelado com professora Cloud `gpt-oss:120b-cloud` e
executor local Qwen 4B para ambos os braços. Uma chamada gerou candidata
inativa dentro do teto (2.881 tokens de entrada, 503 de saída), mas o recibo
reportou `gpt-oss:120b`, diferente da identidade exata exigida no pré-registro.
A candidata foi descartada antes de prática, transferência ou canário; não
há ganho medido nem skill ativa. O estudo passou a guardar separadamente
modelo solicitado, enviado e reportado. Recibos:
`research/NARA_ZIP_V10_CLOUD_TEACHER_PREREGISTRATION_2026-12-06.md` e
`research/NARA_ZIP_V10_CLOUD_TEACHER_RESULT_2026-12-06.md`.
O v11 congelou painel ZIP novo e aceitou a rota Cloud somente com modelo
solicitado, enviado e reportado consistentes. Uma chamada gerou candidata
inativa dentro do limite (2.881 tokens de entrada, 472 de saída), mas o
primeiro braço da prática Qwen terminou sem nota por timeout após cerca de
65 s. A primeira resposta Qwen consumiu 55 s; o contêiner e a ferramenta
inicializaram rapidamente. Transferência e canário não rodaram, sem ganho
medido ou skill ativa. Recibos:
`research/NARA_ZIP_V11_CLOUD_ROUTE_PREREGISTRATION_2026-12-06.md` e
`research/NARA_ZIP_V11_CLOUD_ROUTE_RESULT_2026-12-06.md`.
O v12 congelou um painel novo e trocou o executor pelo mesmo modelo Cloud
da professora, com rota e temperatura idênticas nos braços baseline e
candidata. O preflight sem inferência paga pontuou 1/1 em tarefa de
desenvolvimento pelo Docker e proxy. Na execução única, a candidata fez 1/1
na prática; transferência baseline 1/1 e candidata 1/1, ganho zero. O
canário não rodou e nenhuma skill foi promovida. O proxy registrou 7
chamadas Cloud, 20.357 tokens de entrada e 1.227 de saída, sem custo em
dinheiro reportado. Recibos:
`research/NARA_ZIP_V12_CLOUD_EXECUTOR_PREREGISTRATION_2026-12-06.md` e
`research/NARA_ZIP_V12_CLOUD_EXECUTOR_RESULT_2026-12-06.md`.
Em 07/12, um estudo automático ZIP separado usou `gpt-oss:120b-cloud` como
professora e `qwen3.5:4b` local nos dois braços de execução. A prática marcou
1/1; o caso reservado passou de 0 para 1 e o canário nativo disjunto passou
de 0 para 1. A skill foi ativada apenas no perfil descartável e revertida
automaticamente. É a primeira prova local completa desse ciclo, restrita a
um caso por etapa; não encerra os gates de transferência longitudinal ou
autonomia geral. Recibo: `research/NARA_ZIP_TEACHER_STUDENT_GAIN_2026-12-07.md`.
Um segundo estudo no mesmo dia usou o painel ZIP v1 pré-existente: professora
Cloud, executor local e protocolo congelado. A prática marcou 1/1; quatro
casos reservados passaram de 1/4 para 4/4; três canários nativos passaram de
1/3 para 3/3, sem regressões. Como o painel declarou `evaluation_only`, a
skill não foi ativada em nenhum perfil. O resultado fortalece a prova nessa
família; repetição independente, outras famílias e ganho entre sessões ainda
faltam. Recibo: `research/NARA_ZIP_MULTICASE_GAIN_2026-12-07.md`.
Falhas e timeouts de avaliadores agora preservam recibos sem nota e diagnósticos
locais limitados, inclusive os logs declarados pelo supervisor Docker. O ciclo
de estudo e o artefato da missão carregam a referência por hash após a remoção
do workspace temporário. O diagnóstico não vira feedback reservado, não provoca
nova tentativa e não promove skill. A prova comparativa e o teste pela fila
estão em `research/NARA_EVALUATOR_FAILURE_RETENTION_2026-11-30.md`.

O primeiro incremento da Fase 4 está `verified`. O Evolution Lab congela desenvolvimento, holdout,
limite de regressão, ganho mínimo e custo antes da avaliação; armazena cada variante por SHA-256;
reabre os mesmos bytes antes do canário e da ativação; fixa sessões em andamento à versão anterior;
e mantém histórico de promoção e rollback. O Experience Ledger recebe o custo e o resultado da
avaliação. A fixture `phase4-evolution-fabric-v1` promove o hash exato de uma variante que melhora o
holdout, injeta uma regressão no canário, restaura o baseline e conserva a versão da sessão antiga.

O Learning Fabric desse incremento ingere documentos, sites materializados, imagens, áudio e vídeo
como originais endereçados por conteúdo. Texto local é extraído; áudio/vídeo pode ser transcrito
por um backend local instalado, com idioma configurável, hash próprio da transcrição e ligação
ao original. Vídeo amostra quadros para OCR local e registra hash, instante e texto por evidência,
mesclando a fala e o texto da tela sem perder erros parciais. Sem backend, permanece em
`needs_extraction` com erro visível; transcrição fornecida também recebe hash próprio. Claims só
podem citar trechos existentes e permanecem candidatas até verificador e evidência. Um nome de
repositório GitHub citado literalmente pode ser conferido na API pública oficial, com commit e
respostas arquivadas por hash; isso verifica existência e identidade, não as demais alegações do
vídeo. Vídeos públicos do Instagram, YouTube e Vimeo podem ser adquiridos por URL com `yt-dlp`
opcional, sem cookies, e entram no mesmo caminho de ingestão local; fontes que exigem autenticação
ficam indisponíveis até uma integração específica. Uma fonte arquivada pode gerar
uma candidata de procedimento inativa, com citação exata para cada passo, mesmo sem link de
repositório. Quando a mídia cita um repositório, a candidata também pode carregar a prova da
API oficial do GitHub. A promoção sempre usa o avaliador executável e os casos reservados da
bancada existente, após nova conferência da procedência. Citações exatas não demonstram, por si,
que o passo proposto é verdadeiro ou útil. A mesma fixture ingere documento e áudio com
transcrição e prova a procedência. Entendimento completo de cenas, timestamps por palavra,
GEPA/DSPy e otimização por modelos continuam sujeitos aos gates desta fase antes de `operational`.

Em 29/11/2026, a bancada opt-in `evals/media_live_gate/` decodificou um MP4 PT-BR
sintético de 6,14 s com `faster-whisper` local e OCR macOS Vision: transcrição
correta, 12 quadros amostrados e um quadro com texto útil. O estudo via
`qwen3.5:4b` gerou candidata inativa, mas dois casos reservados deram 1,0 tanto
ao baseline como à candidata, ganho zero. A skill não foi promovida e o
resultado não prova aprendizado transferido nem compreensão de vídeos reais.
Recibos e limites: `research/NARA_MEDIA_LIVE_GATE_2026-11-29.md`.

O primeiro incremento da Fase 5 está `verified`. O `pre_llm_call` da líder executa uma resolução
leve em cada pedido, usando apenas metadados; tarefas simples permanecem com a Nara, e só o
especialista escolhido tem suas instruções completas carregadas por `nara_specialist_get`. O
Resolver consulta skills instaladas, competências observadas, modelos configurados e o catálogo
Legião por referência local, sem copiar seu conteúdo pessoal para o repositório. O catálogo real
desta máquina foi inspecionado pelo adapter: 91 agentes, 91 comandos e 11 orquestradores, e a busca
por análise de planilha selecionou `analista_dados` com o hash do prompt preservado.

O Agent Factory produz planos reproduzíveis com especialista, hash do prompt, modelo, provider,
ferramentas e orçamento. A fixture `phase5-dynamic-team-v1` resolveu três competências distintas,
carregou exatamente os três prompts escolhidos, abriu leases, executou três workers em paralelo,
produziu artefatos separados, sintetizou e concluiu a missão somente após quatro verificações. Ela
mostrou ganho de paralelismo e cobertura sobre o baseline determinístico. A promoção completa da
fase ainda exige repetir o comparativo com chamadas reais de LLM e custo/qualidade em tarefas
representativas, em vez de considerar quantidade de workers como sucesso.
No Kanban Swarm, o requisito `metadata.gate=pass` do verificador agora fica
persistido e impede a liberação do sintetizador mesmo com `force=True` quando
a aprovação não existe. O teste de regressão reabre o banco antes de concluir;
um gate posterior iniciou três processos reais do dispatcher em paralelo,
encerrou um deles com SIGKILL, confirmou a recuperação sem conclusão duplicada
e recebeu a síntese estruturada somente depois do `gate=pass`. O provider
da bancada responde por roteiro controlado; qualidade de três LLMs reais
na mesma equipe e custo representativo ainda não foram medidos. Um ensaio
posterior de duas categorias com Ollama local selecionou 27B para ZIP (3/3
contra 2/3) e 4B para pedidos (empate 2/3, desempatado por latência), com
quatro chamadas de filhos reais. Isso prova seleção diferenciada nessa
bancada pequena, não ganho de equipe ou roteamento geral. Recibo:
`research/NARA_GATE3_QWEN4_QWEN27_SELECTION_2026-12-04.md`.
Uma comparação pareada posterior com 27B local nos dois braços, teto de
384 tokens por chamada e `think=false`, encontrou empate de qualidade na
cotação (3/3 cada), com a equipe 3,7 vezes mais lenta. Na reposição, a equipe
melhorou de 1/3 para 3/3, mas levou 2,3 vezes mais tempo e 3,3 vezes mais
tokens. Os filhos eram reais; nenhum especialista Legião foi selecionado na
reposição. Dois casos não sustentam promoção automática nem ganho de equipe
representativo. Recibo: `research/NARA_TEAM_QWEN27_BOUNDED_2026-12-04.md`.
A rota confiável de delegação agora também aceita `worker_profile` v1 por
worker, reduzindo toolsets aos disponíveis no pai e limitando iterações pelo
teto global. Um child real recebeu somente as ferramentas permitidas; tentativas
de ampliar ferramentas, delegação implícita ou versão desconhecida foram
rejeitadas. Quando o operador mapeia um `source:id` de especialista,
o hook congela identidade, hash do prompt e um token por tarefa; o backend
`nara-measured` confere esse vínculo antes de aplicar o perfil, intersectando
os limites da rota. O child real recebeu apenas as ferramentas permitidas;
token forjado, hash adulterado e tentativa de elevação foram recusados.
Sem mapeamento, a rota conserva o perfil anterior. Custo, memória e ganho
de equipe continuam pendentes. O roteador agora elimina modelos cujo perfil
de ferramentas não cruza com o perfil do especialista antes de classificar
as opções. Perfis compatíveis ainda preservam a interseção e o menor limite
de iterações; um conjunto totalmente disjunto ou política malformada é
recusado. A prova cobre os caminhos de rota congelada e delegação normal,
sem inferência. Recibo: `research/NARA_MIXED_PROFILE_ROUTING_2026-12-04.md`.
A consulta `session_search` agora recusa
perfil diferente no contexto de child, inclusive por link de sessão; o
agente principal mantém o acesso. Isso não estabelece isolamento de memória
por worker enquanto ferramentas de arquivo/terminal puderem ler o mesmo
filesystem. Detalhes: `docs/NARA_SPECIALIST_DISPATCH.md` e
`docs/NARA_CHILD_SESSION_SEARCH_SCOPE.md`.
Uma revisão do executor convencional confirmou que o perfil v1 recusa grants
de memória, mesmo para workers somente com `session_search`. O desenho e a
prova sintética estão em
`research/NARA_WORKER_MEMORY_BOUNDARY_DESIGN_2026-11-29.md`.
Há um modo dedicado e optativo de leitura em `delegate_task`, configurado em
`delegation.scoped_memory_workers`. O supervisor entrega somente registros
temporais ativos explicitamente concedidos ao filho. O worker executa por
inferência textual em um daemon Ollama local de confiança. No replay com
`qwen3.5:4b`, dois filhos do mesmo perfil receberam fatos distintos; cada um
leu o seu, recebeu negativa para o do outro e devolveu o rótulo correto.
A prova e o recibo estão em `evals/scoped_memory_workers/`. O modo exclui
ferramentas genéricas. A reentrega do mesmo envelope de delegação recupera
recibos terminais sem nova inferência e admite irmãos ainda não iniciados.
Um filho previamente admitido e sem recibo recebe estado indeterminado;
retomar uma inferência interrompida continua pendente.
O backend optativo `ollama-local-terminal` agora usa um AIAgent convencional
em processo e perfil temporários, oferecendo somente o terminal Docker
descartável. O broker entrega snapshots dos registros concedidos, sem montar
o perfil/host nem herdar prefill, memória ou credenciais do pai. A prova com
modelo HTTP controlado executou dois filhos com fatos distintos, consultou a
API do Office, repetiu o envelope sem inferência e rejeitou resumo cuja memória
foi revogada. Cancelamento com HTTP bloqueado removeu o contêiner. Uma morte
abrupta do supervisor também removeu contêiner/processos e preservou a admissão
indeterminada, sem reinferir no novo supervisor. O smoke único com Qwen fez
duas chamadas e executou terminal, mas respondeu o ID em vez do conteúdo:
a correção da resposta não passou. O modo permanece optativo, com
`answer_verified: false`; não comprova ganho de equipe ou isolamento de todos
os toolsets do modo padrão. Arquivos do child são temporários e o resultado
retorna como texto. Contrato, configuração e evidências:
`docs/NARA_SCOPED_TERMINAL_WORKERS.md` e
`research/NARA_SCOPED_TERMINAL_WORKER_GATE_2026-11-30.md`.
Um novo ensaio local em 07/12, com a bancada ajustada ao mínimo atual de contexto,
teve uma tarefa de soma respondida exatamente como `51` pelo Qwen 3.5 4B.
O replay não repetiu inferência, a tarefa e o lease apareceram no Office e o
contêiner foi removido. O verificador do ensaio aprovou a resposta, mas o
executor mantém `answer_verified: false` até uma avaliação independente;
isso ainda não mede ganho de equipe. Recibo:
`research/NARA_SCOPED_LIVE_RECHECK_2026-12-07.md`.

A rota `nara-measured` também prepara esse executor dinamicamente: a líder
escolhe IDs de memória por tarefa, e o hook congela especialista, instruções,
modelo local selecionado, endpoint e limites no binding existente. Imagem,
socket e modelos são configurados uma vez, sem cadastrar cada objetivo ou
sessão. Um lote scoped pode executar modelos distintos em paralelo; contexto
explícito e snapshots concedidos substituem a herança do contexto do pai.
A prova com líder e modelos HTTP controlados atravessou `run_conversation`,
hooks reais, terminais Docker e Office: dois especialistas receberam registros
distintos, o replay após recriar a líder não inferiu, e a revogação bloqueou
a reentrega do resumo. A prova encontrou e corrigiu perda de `tool_call_id`
no executor sequencial; o journal agora recebe o envelope também nesse caminho.
O modo exige entrega joined/inline, aceita apenas modelos Ollama locais e
terminal, e ainda recusa lotes mistos, imagens, schemas, subdelegação e teto USD.
Não promove o executor padrão, não prova ganho de equipe nem alimenta reputação
de qualidade a partir do simples término do filho. Configuração e limites:
`docs/NARA_SCOPED_TERMINAL_WORKERS.md`; evidências:
`research/NARA_ROUTED_SCOPED_WORKERS_2026-11-30.md`.

Uma tentativa de desenvolvimento com filho Qwen local percorreu essa cadeia,
leu a memória e calculou `51` no terminal, mas respondeu `**51**` em vez do
inteiro exigido. O oracle permaneceu reprovado; replay sem nova inferência,
estado do Office e limpeza passaram. Não houve promoção nem ganho de aprendizado
declarado. A líder desse ensaio foi controlada, não planejamento autônomo.

Na auditoria de custo por worker, o total estimado conserva o estado `unknown`
quando uma chamada ou child não tem preço/uso verificável, inclusive se chamadas
posteriores forem precificadas. O campo numérico soma apenas parcelas conhecidas;
`0.0` não prova gratuidade. A fixture com child real e os testes de regressão
estão em `research/NARA_WORKER_COST_AUDIT_2026-11-29.md`.
`delegation.max_worker_cost_usd` agora admite contratos explícitos de teto por
requisição completa para a inferência principal de workers convencionais com
`SessionDB` local e rota `custom` Chat Completions. Não cobre gastos de tools,
serviços externos, outros workers ou do principal; não é teto da missão inteira.
A reserva atômica precede cada envio e retry, conserva saldo em erro/uso ausente
e valida a URL e o modelo efetivos. Fallback e inferências auxiliares ficam
indisponíveis nesse modo. Sem contrato suportado, configurar o teto continua
recusando o filho antes da primeira inferência; chave ausente ou nula preserva
execução normal. O contrato é uma afirmação explícita do operador, sem inferir
tarifas: a fatura externa não foi atestada e o gate financeiro geral continua
aberto. Escopo, configuração, limitações e testes reais estão em
`docs/NARA_WORKER_REQUEST_COST_CONTRACTS.md`.

A primeira comparação live local de 29/11/2026 executou dois casos com líder `qwen3.5:4b`,
filhos `llama3.2:3b`, `delegate_task` real e catálogo Legião. As equipes terminaram, mas
empataram em qualidade (2/3 em ambos os casos) e gastaram mais tempo e tokens. Em reposição,
o resolver escolheu um especialista de campanha de tráfego para estoque. A Fase 5 permanece
sem promoção; a bancada e seus recibos estão em `evals/dynamic_team_live/` e
`research/NARA_LIVE_TEAM_AND_NATIVE_MODEL_2026-11-29.md`. A bancada nativa de terminal
confirmou 0/3 tarefas ZIP para `qwen3.5:4b` nesta configuração, sem generalizar a outros modelos.
Depois do ajuste do resolver, a consulta longa de margem escolheu `precificacao` no catálogo
real e estoque deixou de acionar tráfego. A repetição com LLM ainda não mostrou ganho
consistente: margem caiu de 2/3 para 0/3 na equipe; reposição subiu de 0/3 para 1/3,
com mais tempo e tokens nos dois casos. O modelo local de 27B ficou sem nota nas três
tarefas ZIP por exceder o prazo interno antes de chamar o terminal.
A bancada de equipes foi corrigida para colocar o prompt do especialista no
`context` do worker pela mesma função usada na produção, em vez de concatená-lo
ao objetivo. Duas repetições anteriores com líder e filhos `qwen3.5:4b` deram
8/12 critérios para a líder direta e 7/12 para a equipe, sempre com maior
custo/tempo da equipe. Após a correção, reposição empatou 2/3 com mais custo;
margem excedeu 300 s e ficou sem nota. Não houve ganho reproduzível nem
promoção da Fase 5. Recibo: `research/NARA_TEAM_SAME_MODEL_GATE_2026-11-29.md`.
O contexto dos filhos da bancada agora inclui a solicitação original com os
dados necessários à tarefa. No ensaio com `qwen3.5:4b`, margem excedeu
300 s; em reposição, a equipe empatou em 2/3 com a execução direta, porém
levou 107,4 s e 4.394 tokens contra 51,2 s e 1.576 tokens. O gate segue
aberto, sem evidência de ganho medido. Recibos compactos por hash preservam
os critérios pontuados e deixam o timeout sem nota. Recibo:
`research/NARA_TEAM_WORKER_FACTS_GATE_2026-11-29.md`.
Uma alteração experimental colocou a evidência dos workers antes do pedido original
na síntese. Em dois casos reais com líder e filhos `qwen3.5:4b`, a execução direta
marcou 3/6 critérios, e a equipe 2/6, com mais tempo e tokens em ambos. O patch foi
descartado. O avaliador congelado não reconheceu duas recomendações acionáveis,
limite preservado sem reclassificar as notas. A Fase 5 segue sem promoção. Recibo:
`research/NARA_TEAM_PROMPT_ORDER_V2_GATE_2026-11-29.md`.
O painel estruturado v3 congelou casos numéricos inéditos e ações JSON antes
da inferência. Em dois casos com `qwen3.5:4b` e Legião real, a execução
direta acertou 6/6 critérios e a equipe 5/6, com mais tempo e tokens.
Nenhuma resposta antiga foi regraduada e a Fase 5 segue sem promoção.
Recibo: `research/NARA_TEAM_STRUCTURED_V3_GATE_2026-11-29.md`.
Outro prompt experimental explicitou português nos dois braços. No caso real
de reposição, a qualidade empatou 2/3 e a equipe consumiu mais tempo e tokens;
o ajuste não foi promovido. Recibo:
`research/NARA_NEGATIVE_LEARNING_TEAM_GATES_2026-11-29.md`.

O gate local da Fase 6 está `verified`. O Fleet Registry registra ambiente, endpoint, capacidades e
heartbeat, enquanto o Mission Store continua sendo a autoridade única dos leases. O scheduler
recusa host incompatível, preserva handoff por hash, expira o lease do host perdido e só reatribui
quando não há efeito incerto. Receipts confirmados entram na lista explícita de operações que o novo
worker deve pular; receipts pendentes ou `unknown` produzem `reconcile_required`.

A fixture `phase6-local-fleet-failover-v1` inicia dois processos isolados: host A aplica um efeito,
grava estado parcial e morre com código 87; a coordenadora confirma o efeito por observação, entrega
o artefato ao host B, retoma com novo lease e conclui a missão com exatamente um efeito. O adapter e
o contrato estão prontos para transporte remoto, mas a Fase 6 não recebe `operational` antes do
mesmo cenário atravessar SSH/VPS real, queda de rede e incompatibilidade de ambiente observada.

### 3.3 Gates externos e ampliações restantes

O piloto local de estudo ZIP de 07/12 com `qwen3.5:4b` chegou à prática,
mas terminou `no_change`; o piloto `glm-5.4:cloud` falhou na geração do
currículo após selecionar a fonte. Nenhuma skill foi promovida. O recibo da
segunda falha não preservou a causa exata, e a correção de diagnóstico vale
para execuções futuras. Detalhes e hashes:
`research/NARA_LIVE_ZIP_STUDY_2026-12-07.md`.
Na bancada, `--provider ollama-cloud` agora também fixa o oráculo Cloud nos
painéis genérico e v5/v6; antes apenas v7/v8 recebiam essa rota. O teste de
montagem do comando passou, sem nova inferência ou promoção de aprendizado.

- treino e benchmark do detector acústico “Ei, Nara” com dataset PT-BR e hardware real;
- smoke de frota em VPS/SSH real, incluindo queda de rede e incompatibilidade observada;
- credenciais e contas para validar providers cloud e gateways de mensagens escolhidos;
- adapters de ASR/OCR/site e busca híbrida somente quando vencerem as bancadas reservadas;
- benchmark estatístico de equipes e aprendizado com tarefas e modelos variados;
- Nara Memory Gateway para clientes externos autenticados;
- período futuro de paper trading com uma fonte de cotações configurada;
- publicação, assinatura de instaladores e feed próprio, todos dependentes de infraestrutura e
  autorização do proprietário.

## 4. Regra principal de construção

Uma função não será considerada pronta apenas porque existe código, uma classe, uma tela ou uma
demo. Ela só será entregue quando:

1. puder ser acionada por uma interface real;
2. atravessar o mesmo runtime usado pelo produto;
3. persistir o estado necessário;
4. produzir recibos e artefatos observáveis;
5. sobreviver aos cenários de falha definidos;
6. passar por verificação independente;
7. possuir diagnóstico e caminho de recuperação.

Estados oficiais de uma capacidade:

| Estado | Significado simples |
| --- | --- |
| `discovered` | Encontramos a ideia ou o código. Ainda não faz parte do produto. |
| `wired` | Está conectado e pode ser chamado. |
| `verified` | Passou por teste real de comportamento. |
| `operational` | Possui diagnóstico, recuperação e documentação. |
| `promoted` | Pode ficar habilitado por padrão. |

Somente capacidades `operational` ou `promoted` serão mostradas ao usuário como funções prontas.

## 5. Visão de funcionamento

```text
Pessoa / voz / Desktop / terminal / mensageiros / API
                         │
                         ▼
                 Nara Mission Control
              objetivo, estado, tarefas e provas
                         │
       ┌─────────────────┼─────────────────┐
       ▼                 ▼                 ▼
 contexto e memória   líder e equipe   competências e orçamento
       │                 │                 │
       └─────────────────┼─────────────────┘
                         ▼
                Capability Router
        API · arquivos · terminal · web · apps · voz
                         │
                         ▼
            recibos · artefatos · eventos · custos
                         │
               ┌─────────┴─────────┐
               ▼                   ▼
       verificador independente   Evolution Lab
       prova que terminou          aprende e melhora
                                      │
                                      ▼
                          lacunas → estudo → prática
                                      │
                                      ▼
                         prova em tarefa nova → skill
```

Segurança, privacidade e políticas próprias passam por um módulo central versionado. O perfil
inicial permanece `observe_only` e novas regras só entram por promoção explícita.

## 6. Experiência esperada do usuário

Exemplo de missão:

> “Pesquise os melhores fornecedores, monte uma comparação, entre nos sites, peça os dados que
> estiverem disponíveis, crie a planilha e me apresente a recomendação.”

Fluxo esperado:

1. Nara transforma o pedido em uma missão.
2. Registra objetivo, limites, prazo e o que contará como concluído; pergunta apenas quando faltar informação necessária.
3. Divide o trabalho em tarefas dependentes.
4. Escolhe agentes, modelos, ferramentas e máquinas adequadas.
5. Executa primeiro com a menor equipe suficiente e paraleliza quando houver benefício esperado.
6. Mostra progresso sem interromper o trabalho.
7. Guarda cada efeito externo como recibo.
8. Entrega arquivos e evidências como artefatos.
9. Um agente diferente verifica os critérios de conclusão.
10. A missão termina somente depois da verificação.
11. Procedimentos úteis viram memória ou skill candidata, com origem e versão.
12. A skill é testada em uma tarefa nova, em outra sessão, antes da promoção.
13. Lacunas encontradas entram em uma fila de estudo, prática e reavaliação.

## 7. Componentes do produto

### 7.1 Autoridade única sobre a missão

**Função:** manter uma única autoridade sobre objetivo, tarefas, memória, recibos e conclusão,
com o núcleo Nara como loop principal de agente.

**Decisão:** evitar frameworks completos concorrentes comandando as mesmas missões. Bibliotecas,
serviços e uma infraestrutura de execução durável podem ser usados sob essa autoridade.

Antes de construir filas, timers e retomada do zero, comparar uma implementação mínima local com
infraestrutura pronta, incluindo Temporal. LangGraph será referência de persistência e recuperação;
sua adoção não é obrigatória e dependerá de benefício demonstrado e integração sem estado duplicado.

O componente de durabilidade não será uma segunda líder ou memória. Os eventos, estados e IDs
terão proprietários definidos, e telas ou índices serão projeções dessas fontes de verdade.

**Prova de conclusão:** uma conversa iniciada no CLI pode ser observada no Desktop e continuada
por um gateway sem criar outra missão ou sessão lógica. Falhas e retomadas usam os mesmos IDs.

### 7.2 Mission Control

**Função:** ser o cérebro operacional durável da autonomia.

Cada missão guardará:

- objetivo;
- contrato de conclusão;
- restrições, orçamento e prazo;
- tarefas e dependências;
- agentes responsáveis;
- estado atual e próximo passo;
- tentativas, erros e bloqueios;
- recibos, artefatos e evidências;
- checkpoint de retomada;
- versões de plano, skills, prompts, adapters, configuração e runtime usados;
- operações com resultado desconhecido e procedimento de reconciliação;
- motivo de conclusão, falha ou cancelamento.

Estados mínimos:

`draft`, `planned`, `running`, `waiting`, `verifying`, `needs_input`, `completed`, `failed` e
`cancelled`.

**Inspirações:** EVE Workboard, Paperclip e canais do Buzz, reimplementados sobre a base atual.

**Não será feito:** instalar esses runtimes completos como autoridades concorrentes da missão.
Uma fila ou motor de execução poderá servir à mesma autoridade, com contrato explícito.

Falhas recuperáveis acionam leitura do estado, diagnóstico e replanejamento. O supervisor detecta
repetição sem progresso e troca a estratégia; esgotar tentativas não comprova impossibilidade.
Uma retomada continua com as versões registradas ou executa uma migração explícita e registrada.

### 7.3 Event Log

**Função:** registrar cada transição da missão como evento imutável.

O estado atual será reconstruído a partir dos eventos. Isso permitirá explicar decisões, retomar
o trabalho e evitar repetir ações já concluídas.

### 7.4 Receipt Store

**Função:** registrar o efeito observado de cada ação importante.

Cada recibo conterá:

- intenção;
- missão e tarefa;
- agente e modelo;
- ferramenta e alvo;
- chave de idempotência;
- horário;
- resultado observado;
- erro, quando houver;
- artefatos produzidos;
- forma e estado da verificação;
- ID da operação no destino, quando disponível;
- tentativas e versão do adapter;
- estado do efeito: `pending`, `confirmed`, `failed` ou `unknown`.

A intenção e a chave estável serão persistidas antes da chamada externa. A chave precisa ser
aceita pelo destino para deduplicar efeitos; guardá-la apenas localmente não fornece essa garantia.
Se o destino aplicar a ação e a confirmação se perder, a operação ficará `unknown`, mesmo sem
recibo de sucesso. A retomada consultará o destino e reconciliará o efeito antes de qualquer retry.

Sem chave aceita ou consulta conclusiva, não há garantia geral de execução única. A tarefa manterá
a incerteza explícita, aguardará evidência ou solicitará a informação necessária. Uma leitura antes
da escrita, isoladamente, também não elimina corridas e duplicações.

### 7.5 Artifact Store

**Função:** guardar arquivos, relatórios, imagens, vídeos, logs e provas fora do contexto do
modelo.

Os artefatos serão endereçados por hash e ligados à missão. O contexto ativo carrega referências,
não cópias completas de todos os arquivos.

### 7.6 Verificador independente

**Função:** impedir que o executor declare sucesso sem prova.

O verificador recebe o objetivo, os critérios e os artefatos. Ele não recebe a conclusão do
executor como fato.

Resultado técnico:

- `pass`: critério comprovado;
- `fail`: critério reprovado;
- `inconclusive`: evidência insuficiente.

Gate terminal:

- `continue`: ainda existe trabalho observável;
- `complete`: todos os critérios foram comprovados;
- `impossible`: existe impedimento estrutural comprovado e alternativas foram esgotadas.

O juiz final será uma instância diferente daquela que executou a tarefa. Essa separação reduz
influência direta do executor, mas não elimina erros compartilhados entre modelos.

Ordem de evidências preferida:

1. verificação determinística ou consulta ao sistema de destino;
2. execução e inspeção do artefato produzido;
3. observação independente da interface ou do ambiente;
4. julgamento por modelo, com rubrica explícita, para critérios qualitativos.

Exemplos: executar o programa e seus testes relevantes, reabrir o documento, recalcular a planilha,
consultar o registro criado e conferir fontes. Uma resposta persuasiva do executor ou do juiz não
substitui esses resultados. Ausência de prova produz `inconclusive`, não `pass`.

### 7.7 Agente líder

**Função:** manter responsabilidade pela missão inteira.

A líder:

- entende o objetivo;
- cria e atualiza o plano;
- conhece capacidades disponíveis;
- monta a equipe;
- controla orçamento e prazo;
- acompanha bloqueios;
- integra resultados;
- chama o verificador;
- apresenta o resultado final.

### 7.8 Agent Factory

**Função:** criar agentes especializados sob demanda, começando por uma líder e poucos workers.

O dispatcher compara a execução com um agente e com equipe: qualidade verificada, tempo total,
custo e retrabalho. Delegação é preferida em partes independentes, com entradas e saídas claras.
Mais agentes ou três modelos diferentes não serão requisitos artificiais de conclusão.

Papéis possíveis, habilitados conforme a missão:

- planejador;
- pesquisador;
- programador;
- operador de navegador/desktop;
- analista de documentos;
- agente de voz;
- crítico;
- verificador;
- curador de memória;
- criador de skills;
- watchdog;
- roteador de modelos.

Cada agente recebe somente:

- a tarefa;
- o contexto necessário;
- as ferramentas permitidas para aquela tarefa;
- modelo e provider;
- orçamento e prazo;
- critério de conclusão;
- formato de saída.

Podem existir agentes persistentes com nome e histórico, com papéis de especialidade, e workers efêmeros que
desaparecem depois da entrega.

**Integração de especialistas no dispatch nativo (27/11/2026):** o hook de delegação
agora resolve cada tarefa, acrescenta as instruções completas do especialista escolhido
(Legião ou skill instalada) ao contexto do filho e congela essa preparação por sessão/chamada.
O teste com agente principal real e servidor HTTP determinístico comprova a chegada das
instruções ao filho; uma falha técnica na preparação impede o dispatch mesmo com autorização
irrestrita. Isso ainda não completa os perfis com ferramentas/MCP, memória e orçamento por
worker nem demonstra qualidade de uma equipe com modelos reais. Detalhes:
`docs/NARA_SPECIALIST_DISPATCH.md`.

### 7.9 Model Capability Registry

**Função:** conhecer e medir os modelos disponíveis.

Para cada modelo serão registrados:

- provider;
- local ou cloud;
- janela de contexto;
- modalidades;
- uso de ferramentas;
- custo;
- latência;
- disponibilidade;
- qualidade medida por categoria de tarefa;
- falhas e taxa de sucesso verificado.

O sistema não codificará permanentemente “modelo X é o melhor”. A escolha mudará conforme o
resultado medido.

**Incremento implementado em 27/11/2026:** benchmarks duráveis por categoria,
com entradas e avaliador congelados, execução pelo serviço de modelos do host,
recibos verificáveis, custo conhecido/ausente e taxa de sucesso incluindo falhas.
O resolver aceita categoria e usa essas evidências na próxima seleção; o plano
já criado mantém seu modelo. Comandos, formato, critérios e limites estão em
`docs/NARA_MODEL_BENCHMARKS.md`. Inventário amplo, classificação automática,
exploração agendada e integração de todas as superfícies continuam pendentes;
este incremento não comprova superioridade geral de nenhum modelo.
Em 04/12, uma comparação local isolada de Qwen 4B e 27B aplicou dois modelos
diferentes a duas categorias após medição real. O empate de qualidade numa
categoria foi desempatado por latência; o verificador da bancada reproduziu
a regra e recusou uma rota adulterada. Os conjuntos têm apenas três casos por
categoria e não fecham o gate de orçamento e qualidade representativos.
Detalhes: `research/NARA_GATE3_QWEN4_QWEN27_SELECTION_2026-12-04.md`.
O backend `nara-measured` aplica a escolha à criação real de filhos pelo mecanismo
de delegação existente, quando configurado com rotas e categoria. A montagem
completa de todos os campos de Agent Profile e a prova representativa com três
LLMs reais continuam abertas; a prova controlada de alocação está descrita abaixo.

**Entregas comuns e reputação observacional (30/11/2026):** categorias com
avaliador configurado agora congelam o critério antes da delegação, recebem
observações do runtime e avaliam a entrega em processo separado. O registro
inclui identidade do worker, rota observada, ferramentas, resultado íntegro,
artefatos e evidência do avaliador. Apenas entregas avaliadas e compatíveis
com especialista, código, configuração e ambiente do pai influenciam a escolha
do modelo na próxima chamada. Ambiente desconhecido não recebe vantagem;
repetir a observação não executa novamente a avaliação.

A prova vertical controlada percorreu líder, filho, terminal, avaliador e
armazenamento reais: a escolha A/B/A da base mudou para A/B/B após notas 0/1/1.
Sessões com prefill ou prompt de especialista diferentes retornaram à seleção
por capacidades. Isso prova o circuito, não aprendizado geral de um LLM real,
superioridade de um modelo nem a conclusão automática da missão. A taxa exibida
se refere somente às entregas com nota verificável. Esse primeiro incremento
selecionava apenas o modelo do especialista já escolhido. Configuração e limites:
`docs/NARA_WORKER_OUTCOME_REPUTATION.md`; provas:
`research/NARA_WORKER_REPUTATION_2026-11-30.md`.

**Seleção conjunta implementada e verificada em circuito controlado (30/11/2026):**
o dispatcher nativo agora compara combinações relevantes de especialista,
modelo e perfil, eliminando incompatibilidades de modalidade, contexto e
ferramentas antes de consultar a reputação. O host fornece o inventário real
de capacidades, revalidado antes da criação dos filhos; `required_tools`
permite exigir nomes exatos, inclusive sem avaliador. A decisão congelada
registra alternativas, exclusões, motivo e referências às avaliações.
Somente o vencedor recebe suas instruções. Sem histórico válido, a seleção
legada permanece como fallback, com abstenção quando necessária.

Uma missão controlada executou três especialistas, três identidades de modelo
e três conjuntos distintos de ferramentas. A missão seguinte mudou do par
que produziu código errado para o par cuja entrega passou no avaliador;
o código entregue nessa nova tarefa também passou. Foram quatro avaliações
em processos reais, 18 requisições HTTP controladas e ferramentas reais.
Requisito indisponível impediu a criação do worker; repetir a observação não
reavaliou nem duplicou amostras. A suite direcionada de integração passou em
216 testes. Isso verifica o circuito, não raciocínio de LLMs reais: pesquisa
usou uma fonte sintética local, e a exploração foi induzida explicitamente.
Nesse incremento, exploração automática, classificação de categorias, ganho representativo
com LLMs reais e demais requisitos de equipe permanecem abertos.
Contrato: `docs/NARA_JOINT_SPECIALIST_SELECTION.md`; evidências e diferenças
de protocolo da base: `research/NARA_JOINT_ALLOCATION_2026-11-30.md`.

**Exploração automática controlada local (30/11/2026):** categorias configuradas
com avaliador e terminal isolado agora podem acrescentar um desafiante compatível
sem substituir o worker original. A quota pertence à missão e conta admissões
observadas; reservas, inclusive recusadas, sobrevivem ao replay e à reconstrução.
O par recebe o mesmo snapshot durável de memórias, ferramentas e limites, além do
mesmo oracle privado. Somente duas entregas comparáveis e verificadas permitem
que o par influencie a reputação. Falha, falta de modelo ou de orçamento do extra
preservam o original e não produzem promoção.

Quatro gates com HTTP controlado, terminal Docker e avaliadores reais passaram:
sucesso, falha do desafiante, modelo indisponível e perfil incompatível. O circuito
A/A/A/(A+B) passou a escolher B numa missão seguinte; a base continuou em A.
Replay e recriação do pai com restauração nativa não repetiram inferência nem
avaliação. Isso valida o mecanismo; não mede competência de LLM real. Exploração
de tarefas convencionais, classificação automática, inventário amplo, Agent
Profile completo e ganho representativo continuam pendentes. Contrato:
`docs/NARA_CONTROLLED_WORKER_EXPLORATION.md`; prova e limites:
`research/NARA_AUTOMATIC_EXPLORATION_2026-11-30.md`.

**Inventário das rotas configuradas (30/11/2026):** o backend medido pode
consultar catálogos antes de preparar o worker, incorporar capacidades
declaradas e excluir ausências locais confirmadas. A observação é congelada
na decisão; replay não consulta novamente nem muda a rota. A opção é explícita,
sem varredura de serviços ou inferência. O ensaio real no Ollama reconheceu um
modelo instalado e excluiu um nome inexistente; a integração passou em 203
testes. Isso não encerra o inventário amplo, a classificação automática ou
o ganho com LLMs reais. Contrato: `docs/NARA_MODEL_INVENTORY_ROUTING.md`;
evidência: `research/NARA_MODEL_INVENTORY_2026-11-30.md`.
Em duas execuções locais posteriores, o mesmo perfil mediu Qwen 4B e Llama
3B em manifesto ZIP e soma de pedidos aprovados: 2/3 versus 1/3 em cada
categoria. Quatro filhos reais do `nara-measured` usaram e repetiram a rota
Qwen com o cohort explicitado. O custo permaneceu desconhecido, a latência
variou sob carga e o mesmo modelo venceu as duas categorias; portanto isso
não demonstra escolha de modelos diferentes nem superioridade geral.
Recibo: `research/NARA_GATE3_TWO_CATEGORY_MODEL_SELECTION_2026-12-03.md`.

**Entregas de arquivos entre especialistas (30/11/2026):** o executor isolado
agora recebe arquivos autorizados de entregas completas da mesma missão e
devolve um manifesto verificável com arquivos gerados pelo worker. O
Mission Control confirma procedência, conteúdo, limite e revogação antes de
fornecer esses bytes ao próximo worker ou ao avaliador. O registro da
conclusão exige confirmação durável do consumidor; uma queda após a selagem
permite reapresentar a mesma entrega sem executar o modelo outra vez.

Uma prova controlada percorreu líder, três especialistas com ferramentas
distintas, Docker, handoff de `spec.json` para `converter.py` e `report.json`,
três avaliações independentes e replay sem novas requisições. Os três modelos
eram identidades HTTP controladas; o ensaio demonstra integração, não a
qualidade de três LLMs reais nem ganho de equipe. O compartilhamento durável
vale automaticamente para a mesma missão e sessão. Uma importação explícita via
`nara mission delivery-import` agora copia uma entrega completa para outra missão,
com manifesto e bytes verificados, rechecagem transacional de revogação e recibo
próprio no destino. A concessão é uma cópia: revogar a origem depois não revoga o
destino; a missão e a sessão não mudam de dono. Contratos:
`docs/SCOPED_WORKSPACES.md` e `docs/NARA_WORKSPACE_DELIVERIES.md`; evidência:
`research/NARA_WORKSPACE_HANDOFF_2026-11-30.md`.

**Admissão de contexto para workers isolados (02/12/2026):** a escolha de
`scoped_terminal` e `scoped_workspace` agora exige pelo menos 64.000 tokens de
contexto declarado, além do mínimo pedido na tarefa. Isso bloqueia antes da
criação do worker o alias de 16K que falhou na segunda etapa do piloto real.
Os testes de seleção, replay e workspace passaram; não houve novo piloto com
LLM real, portanto ganho de equipe e qualidade da entrega continuam abertos.

**Workspace isolado com modelo cloud (03/12/2026):** a rota
`scoped_workspace` agora aceita `ollama-cloud-workspace` com chave do perfil
dono, sem gravá-la no plano ou journal. A admissão consulta o catálogo cloud;
as ferramentas continuam no Docker privado, sem rede ou mount do host. Um
worker real com `glm-5.3-flash:cloud` usou somente `terminal`, selou um arquivo
de 24 bytes e confirmou limpeza. Outra execução atravessou a rota nativa,
Mission Control e avaliação independente: entregou `spec.json`, recebeu nota
1,0 e reapresentou o mesmo recibo sem nova inferência. A chave não apareceu
no journal nem nos arquivos do perfil de teste. A missão de três especialistas
com handoff cloud, isolamento de Agent Profiles convencionais e ganho
representativo permanecem abertos. Contrato: `docs/SCOPED_WORKSPACES.md`; prova:
`research/NARA_SCOPED_CLOUD_WORKSPACE_2026-12-03.md`.

**Piloto de três especialistas cloud (03/12/2026):** a líder nativa delegou
uma cadeia de especificação, implementação e revisão a três modelos cloud
distintos, com entregas por hash e avaliação privada. Em três execuções, a
primeira etapa passou sempre; a segunda passou uma vez e falhou duas vezes
antes da selagem; a terceira chegou apenas a uma entrega parcial porque faltou
`report.json` ao esgotar cinco iterações. A repetição com oito iterações parou
na segunda etapa. O replay da entrega parcial não fez nova inferência. O gate
de equipe real continua aberto, sem resultado completo nem ganho medido.
Evidência: `research/NARA_CLOUD_THREE_STAGE_2026-12-03.md`.

Falhas de processos de workspace antes da selagem agora retornam um tipo
limitado de erro, validado pelo supervisor, sem copiar stderr ou mensagens da
exceção para o recibo. Uso de API continua desconhecido nessas falhas e
limpeza incerta continua `indeterminate`. Testes locais exercem o processo
filho e o supervisor; as falhas cloud anteriores não foram reclassificadas.

Na delegação convencional, a opção `worktree_isolation: true` agora recusa o
worker antes da primeira ação se a worktree não puder ser criada. O teste
direcionado exercitou a rota real de `_run_single_child` e 38 testes passaram.
Isso evita a queda silenciosa para o diretório compartilhado quando a opção
foi exigida; não constitui confinamento de filesystem nem encerra o requisito
de Agent Profiles completos. Recibo: `research/NARA_WORKTREE_REQUIRED_2026-12-03.md`.

### 7.10 Roteamento em camadas

| Trabalho | Camada preferida |
| --- | --- |
| Classificar intenção, prioridade ou escolher skill | classificador local ou modelo pequeno |
| Buscar, ler e resumir fontes | modelo rápido e econômico |
| Programar, operar ferramentas e testar | modelo executor adequado ao domínio |
| Projetar arquitetura, criticar e verificar | modelo forte e independente |

Classificadores como Laya serão avaliados apenas para decisões tipadas de baixo risco. Eles não
receberão autoridade para planejar, escrever conteúdo ou aprovar o resultado final.

### 7.11 Workers distribuídos

**Função:** usar vários computadores como uma única frota.

Cada máquina publicará:

- CPU, RAM, GPU e VRAM;
- sistema operacional;
- modelos e ferramentas instalados;
- capacidade livre;
- limite de trabalhos simultâneos;
- saúde e último heartbeat;
- custo e desempenho observado.

O dispatcher utilizará fila, lease, cancelamento, artifact handoff e reclaim. Se uma máquina
cair, outro worker poderá assumir a tarefa sem repetir uma ação externa já confirmada.

### 7.12 Memória em cinco camadas

| Camada | Conteúdo | Retenção |
| --- | --- | --- |
| Trabalho | próximo passo, hipóteses e dados temporários | missão atual |
| Episódica | conversas, eventos, chamadas e recibos originais | histórico pesquisável |
| Semântica | pessoas, preferências, projetos, decisões e fatos | entre sessões |
| Procedimental | skills, playbooks e automações verificadas | versionada |
| Reflexiva | falhas recorrentes e estratégias melhores | somente após avaliação |

Cada memória durável terá fonte, data, escopo, confiança, validade e relação `supersedes` quando
corrigir uma informação anterior.

O resumo nunca substituirá o original. Quando necessário, a Nara recuperará a conversa, o
recibo ou o artefato que sustenta a memória.

Um processo de consolidação em segundo plano revisará experiências concluídas, eliminará
redundâncias, proporá correções e ligará fatos a procedimentos. Fatos observados e hipóteses terão
estados distintos. Consolidação não poderá ressuscitar informação substituída ou trocar a origem
por um resumo sem evidência. Busca e atualização serão avaliadas separadamente da geração de texto.

### 7.13 Contexto contínuo

**Função:** trabalhar além de uma janela de contexto sem esquecer a missão.

O modelo receberá apenas:

1. identidade e instruções estáveis;
2. missão e contrato de conclusão;
3. estado atual e próximo passo;
4. memórias relevantes;
5. artefatos necessários;
6. mensagens recentes.

Resultados grandes sairão do prompt e virarão artefatos pesquisáveis. A compactação manterá links
para os dados originais.

#### 7.13.1 Nara Memory Gateway

**Função:** oferecer uma interface única para que a própria Nara e clientes externos autorizados
consultem e proponham informações para a mesma memória canônica, sem criar um cérebro concorrente
em cada provider.

O gateway será exposto por MCP e API local. Codex, Claude, ChatGPT, Grok, agentes locais e futuras
interfaces poderão recuperar contexto da Nara sem copiar toda a base para o prompt ou manter uma
memória paralela. Missões, fatos e procedimentos continuam pertencendo ao runtime Nara.

Operações conceituais:

- `memory.search`: buscar apenas os trechos relevantes para a tarefa e o escopo atual;
- `memory.get`: recuperar o original, a fonte e o histórico de correções;
- `memory.propose`: propor uma nova memória sem promovê-la automaticamente;
- `memory.correct`: propor correção ligada à informação anterior por `supersedes`;
- `memory.receipt`: explicar o que foi recuperado, por quê, de onde e em qual versão.

Cada leitura respeitará usuário, perfil, projeto, missão, agente e validade. Cada escrita externa
entrará como candidata com autor, origem, data, confiança e evidência. Consolidação ou verificação
decidirá se ela será promovida, mesclada, mantida como hipótese ou rejeitada. Um resumo nunca
substituirá silenciosamente o original.

O gateway não enviará a memória inteira ao modelo. Busca híbrida, filtros de escopo e orçamento de
contexto selecionarão o menor conjunto suficiente. A mesma consulta deverá produzir um recibo
inspecionável para que a pessoa entenda qual lembrança influenciou a resposta ou a ação.

### 7.14 Capability Router

**Função:** escolher a forma mais confiável e econômica de agir.

Ordem preferida:

1. API ou conector estruturado;
2. arquivo ou terminal;
3. DOM/CDP do navegador;
4. árvore de acessibilidade;
5. visão e coordenadas;
6. intervenção humana quando o resultado não puder ser observado.

Cada capacidade declarará disponibilidade, custo, latência, cancelamento, idempotência e forma de
verificação.
Uma rota já confirmada por recibo agora é reutilizada após reinício, mesmo
quando os adapters disponíveis mudam; o mesmo identificador para outra tarefa
é recusado. A regressão foi reproduzida antes da correção. Isso prova
continuidade da decisão, não execução em todas as superfícies.

### 7.15 Controle do computador

Escopo planejado:

- arquivos e pastas;
- terminal e processos;
- navegador local e isolado;
- aplicativos desktop;
- Electron;
- APIs e MCPs;
- máquinas remotas por SSH ou A2A;
- simulador iOS;
- Android em fase posterior;
- câmera, microfone e outros dispositivos somente por adapters explícitos.

O sistema observará novamente o alvo depois de ações com efeito para confirmar o resultado.

Em 29/11/2026, um gate local acionou as ferramentas reais `terminal` e
`browser_exec` por `model_tools.handle_function_call` em perfil temporário:
o terminal calculou o hash de uma página própria, o browser submeteu um
formulário em loopback e uma verificação HTTP separada confirmou exatamente
um POST antes e depois de reiniciar a sessão do browser. Missão, recibos e
artefato ficaram ligados no Event Log. Isso demonstra terminal e navegador
locais; mouse global, sites externos, LLM e recuperação do processo principal
permanecem sem prova neste gate. Recibo:
`research/NARA_COMPUTER_CONTROL_GATE_2026-11-29.md`.

Um segundo gate macOS executou `computer_use` real numa janela AppKit de teste
própria. A Nara encontrou a janela por PID/título, capturou o botão na árvore
AX e acionou `click(element=1)`; o próprio aplicativo gravou o estado
`clicked`, verificado fora do driver em duas execuções locais. O driver não
verificou o efeito (`effect: unverifiable`); a prova vem do aplicativo. Este
gate comprova o clique AX nesse alvo acessível, não clique por pixel,
apps arbitrários ou controle sem permissões do macOS. Recibo:
`evals/computer_use_ax_gate/README.md`.
A bancada opt-in de coordenadas permanece `blocked`: a janela própria foi
listada, mas a captura retornou `0×0`; nenhum clique foi despachado. Uma
captura anterior revelou diferença entre pontos AX e pixels locais Retina,
sem prova de efeito após conversão. O gate exige captura válida e estado
observado no próprio aplicativo antes de passar. Diagnóstico:
`evals/computer_use_coordinate_gate/README.md`.
Uma nova bancada macOS usou `model_tools` → `computer_use` → `cua-driver`
em janela AppKit própria. Calculou o centro do campo em pixels locais,
clicou, digitou com leitura de volta confirmada e pressionou o botão AX.
O arquivo gravado pela janela confirmou o efeito fora do driver; missão,
dois recibos e verificação terminaram confirmados. A prova cobre apenas
esse alvo controlado, sem seleção autônoma por LLM ou apps arbitrários.
Recibo: `research/NARA_NATIVE_MOUSE_TEXT_GATE_2026-11-29.md`.
O ensaio opt-in com escolha de ações pelo `AIAgent` local ainda não
passou: `qwen3.5:4b` devolveu coordenadas inválidas, o 27B de 16K
foi recusado pelo contexto mínimo e o 27B de 64K não respondeu em
tempo útil. O validador impediu entrada e não houve efeito no app.
O harness ganhou prazo rígido próprio de 90 s para ensaios futuros;
isso não promove controle autônomo por LLM. Recibo:
`research/NARA_LLM_NATIVE_DESKTOP_V1_GATE_2026-11-29.md`.
Um protocolo v2 congelado antes da inferência ofereceu ao `AIAgent` local
somente os alvos calculados da janela própria. Em um único ensaio com
`qwen3.5:4b`, o modelo devolveu três ações válidas; o `computer_use` de produção
as executou, a leitura AX confirmou o texto e um marcador independente
confirmou o botão. Missão, recibos e verificação passaram. A prova cobre
planejamento guiado e execução supervisionada nessa janela descartável, sem
promover controle de aplicativos arbitrários. Protocolo e recibo:
`research/NARA_LLM_NATIVE_DESKTOP_V2_PROTOCOL_2026-11-29.md` e
`research/NARA_LLM_NATIVE_DESKTOP_V2_RESULT_2026-11-29.md`.
Um gate v3 pré-registrado mostrou ao modelo duas janelas descartáveis. Em um
único ensaio, ele escolheu o ID da janela correta, mas usou a coordenada da
outra e um formato de ações inválido; o validador bloqueou tudo antes de
mouse/teclado, e nenhum marcador apareceu. O ensaio é negativo para seleção
confiável entre janelas. O harness agora fecha planos rejeitados antes do
dispatch como missão falha com recibos sem efeito e verificação negativa,
sem regraduar a tentativa original. Recibos:
`research/NARA_LLM_NATIVE_DESKTOP_V3_RESULT_2026-11-29.md` e
`research/NARA_LLM_NATIVE_DESKTOP_V3_FAILURE_ACCOUNTING_2026-11-29.md`.
No v4, a hipótese foi reduzida à escolha semântica do ID entre duas janelas;
o executor obteria AX fresca e calcularia as ações. O pré-teste determinístico
passou. Na única inferência, o Qwen 4B devolveu o ID correto, mas como número
isolado em vez do JSON exigido. O parser bloqueou antes de input, sem efeito
nas janelas; missão, recibos e verificação ficaram negativos. Isso não promove
controle via LLM. Recibos: `research/NARA_LLM_NATIVE_DESKTOP_V4_PROTOCOL_2026-11-29.md`
e `research/NARA_LLM_NATIVE_DESKTOP_V4_RESULT_2026-11-29.md`.
O gate v5 com `AIAgent` cloud retornou JSON correto para Report, mas a captura
AX fresca falhou antes de input; missão e verificação ficaram negativas. Um
pré-teste determinístico v6 com relistagem e até três tentativas somente de
leitura AX passou. No v6 pré-registrado, uma inferência cloud escolheu Report
em JSON; o `computer_use` executou na janela própria, AX confirmou texto,
marker independente confirmou o botão e Draft permaneceu intacta. Missão,
dois recibos e verificação passaram. Isso comprova o caminho **guiado entre
duas janelas próprias** pela rota Nara cloud, sem estabelecer controle de
aplicativos arbitrários, custo total ou modelo servido atestado. Recibos:
`research/NARA_LLM_NATIVE_DESKTOP_V5_RESULT_2026-11-29.md` e
`research/NARA_LLM_NATIVE_DESKTOP_V6_RESULT_2026-11-29.md`.
Em 03/12, duas novas tentativas do planejador local v2 devolveram ações
fora de ordem e foram bloqueadas antes de input, mostrando que o sucesso local
anterior não comprova repetibilidade. Uma rota cloud com o mesmo validador
escolheu três ações válidas em uma chamada; `computer_use` executou na janela
própria, AX confirmou o texto e o marcador independente confirmou o botão.
Missão, recibos e verificação passaram. Continua sendo uma prova delimitada à
fixture, não autonomia geral do Desktop. Recibo:
`research/NARA_LLM_NATIVE_ACTION_CLOUD_2026-12-03.md`.
Um gate posterior combinou seleção e ações na mesma chamada cloud entre duas
janelas AppKit próprias. O plano escolheu Report, clicou no campo, digitou o
texto exato e pressionou Record. AX e o marcador da janela confirmaram os
efeitos; Draft não recebeu texto nem marcador. Missão e dois recibos passaram.
A prova continua restrita às janelas controladas e a uma execução; não mede
confiabilidade em outros aplicativos. Recibo:
`research/NARA_LLM_TWO_WINDOW_CLOUD_ACTION_2026-12-03.md`.

Uma tentativa posterior com a Calculadora real do macOS listou o aplicativo e
a janela, mas a captura AX/visual voltou `0x0` sem elementos ou imagem; nenhum
input foi enviado. O `computer_use` agora trata essa resposta como
`capture_unavailable` e descarta o alvo ativo para impedir ação sobre uma
observação vazia. O problema da captura real permanece aberto. Recibo:
`research/NARA_REAL_APP_EMPTY_CAPTURE_2026-12-03.md`.

Um gate seguinte operou o TextEdit instalado no Mac sobre um arquivo próprio:
AX capturou a janela, o driver recusou o clique semântico, a Nara usou a
coordenada alternativa após captura fresca, digitou e salvou. AX confirmou o
texto, e a leitura independente do arquivo confirmou os bytes. A missão
concluiu com dois recibos verificados; o aplicativo foi encerrado. As ações
foram determinadas pela bancada, não por LLM, e a prova vale para um
aplicativo real, sem promover autonomia geral do Desktop. Recibo:
`research/NARA_REAL_TEXTEDIT_GATE_2026-12-03.md`.

Uma repetição posterior, ainda em 03/12, encontrou o TextEdit próprio, mas o
driver devolveu captura sem elementos AX e reportou `ax_window_unresolved`.
O gate bloqueou sem input; o `computer_use` agora trata captura `mode=ax` sem
árvore como `capture_unavailable` e descarta o alvo. O sucesso anterior não
estabelece disponibilidade atual ou repetibilidade. Duas tentativas isoladas
com Ollama local também não passaram o validador do plano e não foram
promovidas. Diagnóstico: `research/NARA_AX_DEGRADED_CAPTURE_2026-12-03.md`.
O diagnóstico seguinte localizou a janela própria em outro Space do macOS.
Após ativar o TextEdit e conferir o título em cada captura, duas execuções
determinísticas terminaram com arquivo, recibos e verificação confirmados.
A causa de capturas AX vazias com janela visível ainda não foi isolada, e
esse resultado não valida planejamento por LLM no aplicativo real.
No gate de três superfícies da mesma missão, terminal e navegador ficaram
confirmados e o servidor recebeu exatamente um POST; a captura AX da janela
AppKit própria retornou `capture_unavailable` mesmo após ativação limitada.
Nenhum clique foi enviado e o Gate 5 conjunto ficou bloqueado nesse
ensaio. Recibo: `research/NARA_GATE5_MULTISURFACE_BLOCKER_2026-12-03.md`.
Uma checagem independente com Orca também não obteve AX da mesma janela
AppKit visível, enquanto o doctor global reportou permissão geral disponível.
A causa específica de janela, Space ou serviço segue aberta. Recibo:
`research/NARA_GATE5_AX_INDEPENDENT_DIAG_2026-12-03.md`.
Após novo reinício em 04/12, o gate AX da janela própria passou novamente com
efeito independente. A janela `.app` do gate por coordenadas permaneceu com
captura vazia no CuaDriver, inclusive após relistar seu PID e título exatos;
o Orca capturou e clicou a mesma janela em ensaio independente. Nenhum clique
da Nara foi enviado no gate por coordenadas, e o gate conjunto de três
superfícies ainda estava aberto nesse ensaio. Recibo:
`research/NARA_GATE5_AX_RECOVERY_AND_COORDINATE_2026-12-04.md`.
Uma bancada posterior passou por terminal, navegador e desktop na **mesma
missão** e no caminho real das três ferramentas. O terminal confirmou o hash
da página própria, o servidor confirmou exatamente um POST mesmo após reinício
da sessão do browser, e o aplicativo AppKit escreveu `clicked` após a ação AX
da Nara. O banco reconstruído apresentou três recibos `confirmed`, verificação
final `pass` e missão `completed`. A recaptura AX encontrou a mesma janela,
mas não expôs o rótulo atualizado; o marcador do aplicativo foi a prova
independente do efeito. Isso fecha a prova local determinística das três
superfícies, enquanto planejamento por LLM, aplicativos arbitrários,
execução remota e retomada da missão após queda do processo seguem abertos.
Recibo: `research/NARA_GATE5_MULTISURFACE_PASS_2026-12-04.md`.
O hook de recibos da missão passou a distinguir chamada de ferramenta bem
sucedida de efeito de desktop ainda incerto. Um `computer_use` com
`effect=unverifiable` registra `unknown` até verificação independente, mesmo
quando a chamada retornou `ok`; o teste atravessa o dispatch real com backend
controlado. Recibo: `research/NARA_DESKTOP_EFFECT_RECEIPT_2026-12-04.md`.
Um gate adicional deu a um `AIAgent` real as ferramentas `terminal`,
`browser` e `computer_use` e mediu o efeito de uma tarefa de navegador. Com
`glm-5.3-flash:cloud` solicitado, ele escolheu apenas `browser_exec` e o
servidor próprio registrou exatamente um POST; a execução terminou em 25,51 s.
Com `qwen3.5:4b` local solicitado, houve duas chamadas `browser_exec`, mas
nenhum POST; a conversa terminou com relato de falha em 83,64 s. O modelo
servido não foi atestado pelo servidor. É uma comparação de um caso isolado,
que orienta a escolha do modelo para novos ensaios, sem validar roteamento
geral, desktop guiado por LLM ou autonomia da missão completa. Runner e
recibos: `evals/computer_control_gate/run_model_browser.py` e
`research/NARA_MODEL_BROWSER_GATE_2026-12-04.md`.
Na etapa seguinte, um `AIAgent` real planejou **uma missão** com as três
superfícies. Ele usou terminal para o hash, `browser_exec` para um único POST e
`computer_use` para capturar e clicar o botão AppKit próprio. O runner vinculou
o turno a uma tarefa da missão: sete recibos ficaram `confirmed`, o artefato
de verificação foi preservado e a missão terminou `completed` com 24 eventos.
O clique chegou como `effect=unverifiable` e só foi confirmado depois que o
aplicativo escreveu o marcador `clicked`. O ensaio passou duas vezes; na última,
a captura enviada ao LLM continha apenas elementos da fixture. O runner
descobriu previamente o PID, a janela e o botão exatos e limitou ações do
modelo a esse alvo. Isso verifica planejamento e execução do LLM numa missão
local própria; aplicativos arbitrários, recuperação após morte do processo,
máquinas remotas e identidade do modelo atestada continuam abertos. Recibo:
`research/NARA_MODEL_MULTISURFACE_GATE_2026-12-04.md`.
Um gate de continuidade posterior interrompeu com `SIGKILL` o processo do
`AIAgent` depois que `browser_exec` enviou um formulário próprio e antes do
hook de assentamento do recibo. Em novo intérprete e no mesmo perfil temporário,
o supervisor encontrou o recibo `pending` e marcou a missão `needs_input`.
O browser da Nara leu o estado do servidor, a conferência independente manteve
exatamente um POST, e o recibo original foi reconciliado como `confirmed` sem
novo envio. A missão terminou `completed` com artefato e 19 eventos. A
recuperação foi orquestrada pelo runner específico desse destino; não prova
reconciliação automática de sites arbitrários, retomada do turno interrompido
nem queda do gateway inteiro. Recibo:
`research/NARA_MODEL_BROWSER_CRASH_RECOVERY_2026-12-04.md`.

No Kanban, a próxima reivindicação da tarefa projeta uma nova concessão no
Mission Control quando o histórico confirma que a execução anterior encerrou
por queda ou limite de requisições. O teste local envia `SIGKILL` ao worker
e ao processo do dispatcher após o commit do Kanban e antes da notificação
ao Mission Control. Ao reabrir os bancos, a reivindicação pelo mesmo
responsável encerra a concessão anterior e mantém ativa apenas a nova.
Esse ensaio cobre a recuperação da concessão na nova tentativa. A retomada
do turno interrompido e a reconciliação de efeitos dessa execução seguem
como provas separadas.

O supervisor agora reconcilia automaticamente um `write_file` local quando o
recibo preparado antes da chamada contém o caminho resolvido e SHA-256 exato,
e uma leitura após reinício confirma os bytes no destino. O teste reabre o
Mission Store, não repete a escrita e mantém `needs_input` quando o arquivo
diverge. A reconciliação é específica para arquivo local; efeitos em browser,
terminal, SSH e aplicativos sem observador continuam exigindo evidência própria.
Recibo: `research/NARA_LOCAL_FILE_EFFECT_RECOVERY_2026-12-04.md`.

### 7.16 Voz e palavra de ativação

**Objetivo:** permitir conversa natural semelhante a um assistente sempre disponível.

Recursos:

- wake word local e configurável;
- conversa em português;
- streaming de voz;
- interrupção enquanto a Nara fala;
- detecção de fim de fala;
- STT, LLM e TTS substituíveis;
- voz ligada à mesma sessão durável do texto;
- acompanhamento falado de missões longas;
- modo de reunião com captura, diarização, transcrição e resumo;
- nome Nara e frase “Ei, Nara” definidos; treino e benchmark próprios do detector como entrega necessária.

OpenAI Realtime, LiveKit, Pipecat, PersonaPlex, Whisper, Parakeet e opções locais serão adapters,
não donos da memória ou da missão.

### 7.17 Agenda e operação contínua

**Função:** ficar disponível sem manter um LLM pensando em loop infinito.

O gateway e o scheduler serão mantidos por supervisor do sistema. Workers acordarão por evento,
prazo, mensagem, recuperação ou trabalho pendente.

Recursos:

- cron e tarefas recorrentes;
- timezone explícito;
- prevenção de execução duplicada;
- jobs retomáveis;
- entrega de resultados em qualquer canal configurado;
- watchdog para travamentos e prazos.

### 7.18 Protocolos e integrações

- **MCP:** ferramentas, recursos, prompts, apps e operações longas;
- **ACP:** integração com agentes e ambientes compatíveis;
- **A2A:** delegação para agentes remotos opacos;
- **plugins:** capacidades opcionais sem aumentar o core;
- **skills:** conhecimento procedimental carregado sob demanda;
- **gateways:** mensageiros e canais externos;
- **APIs:** conectores diretos quando forem mais confiáveis que a interface visual.

As regras de acesso das integrações serão definidas no módulo separado da Fase 9.

### 7.19 Experience Ledger

**Função:** registrar o que realmente funcionou.

Para cada missão:

- modelos e estratégia usados;
- ferramentas acionadas;
- tempo, tokens e custo;
- falhas, retries e correções;
- intervenções humanas;
- critérios aprovados ou reprovados;
- artefato final;
- feedback do usuário;
- lições candidatas.

Esse ledger será a matéria-prima da evolução, não uma impressão subjetiva do modelo.

`nara mission ledger-retention` mostra o estado local do Experience Ledger: quantidade e
intervalo dos eventos originais, tamanho lógico alocado pelo SQLite e limite da projeção de
atividade no Office. A projeção limita a apresentação, não os registros. O ledger não tem
expiração automática configurada; o comando apenas diagnostica e não exclui eventos. A política
de eventual exclusão dos originais ainda requer decisão explícita. Conversas e receipts têm seus
próprios armazenamentos, fora deste diagnóstico.

Também registrará versões, IDs das avaliações, tarefas em que a lição foi reutilizada, vínculo
com lacunas de competência e diferenças frente ao baseline. O custo de estudar, avaliar e
consolidar memória entra no custo total da melhoria.

### 7.20 Learning Fabric multimodal

**Função:** aprender com experiências e código desde o início; ampliar depois para documentos,
sites, áudio e vídeo. A ingestão multimodal completa não será pré-requisito para aprender.

O primeiro ciclo será: missão real → diagnóstico → procedimento candidato → avaliação em sessão
nova → promoção ou rejeição. A prova utilizará tarefas diferentes das usadas na extração.

Estudo ativo partirá de lacunas priorizadas no System Competence Registry, com objetivo de estudo,
fontes, exercício, resultado observado e teste de transferência. Ler ou resumir um conteúdo não
será registrado como domínio da competência.

Pipeline:

```text
fonte
  -> aquisição temporária
  -> hash e metadados
  -> transcrição e timestamps
  -> cenas, quadros e OCR
  -> fusão de fala, tela e legenda
  -> extração de afirmações e projetos
  -> verificação em fontes primárias
  -> proposta de memória, skill, experimento ou descarte
  -> avaliação isolada
  -> promoção ou rejeição
```

Aprendizagem ativa:

- gerar explicação do conteúdo;
- formular perguntas e exercícios;
- testar o agente em casos que não estavam no material de estudo;
- registrar onde errou;
- promover somente a competência demonstrada.

As regras de autoridade de conteúdo externo e instalação serão especificadas na Fase 9.
Procedência e teste de competência fazem parte do aprendizado desde as primeiras fases.

### 7.21 Skills e catálogo de especialistas

**Função:** adicionar conhecimento sem inflar o prompt permanente.

Fontes:

- catálogo atual de skills;
- Legião-Local;
- projetos públicos analisados;
- procedimentos aprendidos em missões reais;
- skills criadas pelo próprio Evolution Lab.

Cada skill candidata precisará de origem, licença, hash, versão, análise, teste, eval e rollback.
O router carregará somente as skills necessárias para a tarefa atual.

Uma skill incluirá entradas, pré-condições, passos, saídas esperadas, falhas conhecidas e forma de
verificação. Procedimentos estáveis poderão virar scripts ou ferramentas reutilizáveis com testes
relevantes. A promoção exige reuso em caso novo; salvar um texto não comprova aprendizado.

#### 7.21.1 Specialist Resolver e uso do Legião

**Função:** verificar, no início de cada missão e quando surgir uma nova subtarefa, se já existe um
especialista adequado e qual modelo demonstrou melhor capacidade para executá-la.

Toda missão passará por uma resolução leve de competência. Isso não significa criar um worker para
cada pergunta simples. A Nara continuará executando diretamente quando delegar custar mais do que
ajudar. Quando a tarefa exigir especialização, o resolver seguirá este fluxo:

1. transformar a tarefa em um contrato de competência, modalidade, ferramentas, ambiente, custo,
   prazo e critério de conclusão;
2. consultar System Competence Registry, skills instaladas, módulos de domínio e Legião-Local;
3. filtrar candidatos por pré-condições, validade, ferramentas, licença, histórico e disponibilidade;
4. consultar o Model Capability Registry para combinar o especialista com o LLM mais adequado;
5. comparar execução direta, um especialista ou uma pequena equipe pelo ganho esperado;
6. instanciar somente os escolhidos com contexto mínimo, ferramentas, orçamento e formato de saída;
7. verificar o resultado e registrar agente, modelo, custo, falhas e qualidade no Experience Ledger;
8. criar ou estudar um especialista novo somente quando os candidatos existentes não atenderem.

O Legião será o primeiro catálogo privado de templates especializados, não um runtime concorrente.
Suas instruções descrevem papéis, métodos e cadeias; a Nara fornece missão, memória, modelo,
ferramentas e verificação. Um template não ficará preso a um provider: requisitos de capacidade
serão separados da escolha do LLM para que o mesmo especialista possa usar modelo local ou cloud.

O roteamento não será baseado apenas no nome ou na descrição do agente. Cada combinação
`especialista + modelo + ferramentas + versão` acumulará resultados por categoria de tarefa. A
seleção privilegiará competência demonstrada, disponibilidade e custo total. A decisão produzirá
um recibo explicando por que o especialista e o LLM foram escolhidos, quais alternativas existiam e
se houve fallback. Preferência explícita da pessoa prevalece quando o modelo puder executar a tarefa.

Os 91 templates e 11 orquestradores já recuperados do Legião não serão carregados juntos no prompt.
Busca por metadados e competência apresentará poucos candidatos; somente as instruções escolhidas
entrarão na sessão do worker. Orquestradores do Legião podem servir como templates de fluxo, mas a
Nara permanece a única autoridade sobre missão, memória, orçamento e conclusão.

### 7.22 Evolution Lab

**Função:** permitir evolução automática avaliada, iniciando por skills e ampliando o alvo conforme os resultados.

Ordem de mudanças, da mais simples para a mais arriscada:

1. contexto temporário;
2. memória;
3. skill ou playbook;
4. prompt, configuração ou roteamento;
5. plugin ou código;
6. ajuste ou treinamento de modelo.

Toda variante passará por:

- hipótese explícita;
- dataset ou fixture versionada;
- baseline;
- execução isolada;
- separação entre material de estudo, conjunto de desenvolvimento e conjunto de prova reservado;
- comparação de qualidade, custo total e regressões;
- prova em tarefas novas e sessões novas, sem expor a solução esperada ao executor;
- canário;
- promoção versionada;
- monitoramento;
- rollback automático.

Mudanças de código serão produzidas em branch/worktree isolado. A instalação ativa não será
reescrita diretamente pelo agente.

O avaliador poderá usar referências e resultados esperados que não são expostos ao executor.
A variante não editará o conjunto de prova, a rubrica ou o avaliador para aprovar a si mesma.
Se o conjunto reservado for usado para guiar uma nova otimização, deixará de ser prova reservada
e deverá ser substituído. Múltiplas execuções registrarão variabilidade e falhas, sem escolher
apenas a melhor tentativa.

Comparações mínimas:

- mesmo modelo, ferramentas e orçamento, com e sem experiência retida;
- baseline e variante em tarefas não usadas na otimização;
- qualidade, custo, latência, intervenções e regressões por categoria.

GEPA e Agent Lightning Skill serão as referências principais do protótipo. DSPy é biblioteca
opcional; o candidato upstream de autoevolução exige correção e validação da exportação antes de adoção.
O estado de cada recurso externo será verificado na integração: evolução de código, prompts e
loop contínuo não será presumida implementada pela descrição geral de um projeto.

### 7.23 Desktop e escritório visual

Telas planejadas:

- conversa e voz;
- projetos e missões;
- canais por missão;
- equipe de agentes;
- tarefas e dependências;
- artefatos;
- memória;
- agenda;
- custos e orçamento;
- traces e recibos;
- avaliações;
- Evolution Lab;
- configurações de providers, modelos, ferramentas e políticas.

O escritório visual mostrará agentes reais, não personagens decorativos.

Estados visuais:

`idle`, `planning`, `working`, `waiting`, `verifying`, `blocked`, `completed`, `failed` e
`offline`.

Cada agente mostrará:

- nome e papel;
- modelo;
- missão e tarefa;
- duração e custo;
- ferramenta atual;
- último heartbeat;
- bloqueio;
- artefatos e resultado.

Fechar o Desktop não interromperá os workers. A animação será apenas uma projeção do event stream.

### 7.24 System Competence Registry

**Função:** medir o que a Nara inteira consegue executar, além da capacidade isolada do modelo.

Cada competência registrará:

- tarefa e domínio, com pré-condições e ambiente de execução;
- modelos, ferramentas, adapters e versões necessários;
- evidências, data e conjunto de avaliação;
- taxa de sucesso, falhas, custo e tempo observados;
- limites conhecidos, validade e gatilhos de reavaliação;
- skills relacionadas e lacunas ainda abertas.

As classificações distinguirão competência não testada, em prática, demonstrada e desatualizada.
Elas não substituem os estados de entrega da seção 4: uma integração pode ser operacional sem
ter competência demonstrada em todos os usos. Mudanças de modelo, ferramenta ou ambiente exigem
reavaliação proporcional ao impacto. O catálogo não afirmará domínio universal a partir de um caso.

### 7.25 Fila de lacunas e estudo ativo

**Função:** transformar dificuldades observadas em trabalho de aprendizado autônomo.

Fluxo:

1. detectar uma falha ou falta de competência e preservar sua evidência;
2. distinguir problema de acesso, ferramenta, conhecimento, procedimento ou verificação;
3. priorizar pelo impacto em missões e recorrência, considerando custo e tempo;
4. definir o resultado de aprendizado e pesquisar documentação e exemplos;
5. praticar em ambiente de teste com feedback observável;
6. avaliar em caso novo, sem reutilizar a solução do exercício;
7. atualizar skill e competência apenas após ganho demonstrado;
8. registrar falha, alternativa ou bloqueio quando o estudo não resolver a lacuna.

A fila usará as mesmas missões, eventos e artefatos do produto. Estudo em segundo plano acordará
por eventos ou agenda e terá orçamento e critério de parada; não haverá loop permanente de LLM.

### 7.26 Avaliação longitudinal do aprendizado

**Função:** comprovar que experiência anterior melhora trabalho futuro.

A bancada combinará tarefas reais representativas com referências como PAST-Bench. Usará sessões
novas, condições equivalentes e controles com persistência ligada e desligada. Provas serão
separadas por fatos, procedimentos, busca proativa e substituição de informação desatualizada.

Além da nota final, os traces deverão demonstrar que a lição foi salva, recuperada e aplicada.
Serão relatados resultados negativos, regressões, custo de aprendizado e variação entre tentativas.
O baseline será mantido; um resultado isolado ou um benchmark público não comprova capacidade geral.

### 7.27 Segurança, privacidade e políticas próprias

**Estado registrado:** o PDP versionado está ativo em `default-observe-only-v1`. Sem regras
promovidas, ele observa e registra sem acrescentar recusas próprias; continuam valendo os limites do
modelo e do provider. Versões de produção podem exigir confirmação exata de uso único ou negar uma
ação, sempre com explicação, promoção atômica e rollback.

O mesmo módulo atende CLI, voz, gateway, subagentes e frota. A camada de privacidade começa com
telemetria, transcrição, câmera, biometria e traces sensíveis desligados e retenção de mídia em
zero. Regras concretas para instalação de pacotes, ações comerciais, publicações, contato externo
ou bots entram somente depois de revisão e promoção explícita pelo proprietário.

Idempotência, integridade do estado, locks, leases, validação de formatos, recuperação e versões
continuam nas fases iniciais porque são necessários para executar e retomar corretamente.

### 7.28 Nara Trading Lab

**Função:** adicionar pesquisa de mercado, avaliação de estratégias e operação financeira como um
módulo de domínio opcional, sem transformar trading em responsabilidade permanente do core.

O Trading Lab será um plugin com serviço próprio e adapters de dados e corretoras. Ele reutilizará
Mission Control, memória, Agent Factory, Model Capability Registry, eventos, recibos, artefatos,
agenda, verificador e escritório visual da Nara. Não terá outra líder, outra memória nem um loop de
autonomia concorrente. Quando o laboratório estiver desativado, seus especialistas e ferramentas
não serão enviados aos modelos nem aumentarão o core.

Uma instalação da Nara poderá manter vários laboratórios isolados, por exemplo `Cripto Pesquisa`,
`Ações Brasil` e `Carteira Longo Prazo`. Cada laboratório terá universo de ativos, moeda, fontes,
benchmark, estratégia, orçamento, modo operacional, credenciais, histórico e limites próprios.

#### 7.28.1 Como a pessoa usará

Pela conversa ou voz:

> “Nara, crie um Trading Lab para estudar Bitcoin e Ethereum. Comece somente com pesquisa e
> backtest; compare com comprar e manter e me mostre os riscos.”

Pelo Nara Office, a pessoa acompanha o estado persistido do laboratório. Pela conversa, a líder usa
as ferramentas `nara_trading_init`, `nara_trading_backtest` e `nara_trading_status`. Uma superfície
CLI `nara trading` oferece criação, consulta, backtest, mudança de modo e
controles de pausa/kill switch sobre o mesmo banco do plugin, sem criar outra
autoridade de estado. Uso e limites: `docs/NARA_TRADING_LAB.md`.

Depois da criação, pedidos comuns serão naturais:

- “Analise por que o laboratório não abriu posição hoje.”
- “Compare a estratégia atual com buy-and-hold, incluindo taxas e slippage.”
- “Rode novamente sem usar notícias posteriores à data simulada.”
- “Mostre quais agentes discordaram e quais evidências usaram.”
- “Pause novas ordens, mas continue coletando dados.”

No escritório visual, o Trading Lab será uma sala da Nara. Cada analista, comitê ou executor exibido
corresponderá a um agente ou serviço real. Clicar nele mostrará tarefa, modelo, dados, decisão,
custo, estado, exposição, artefatos e recibos. A sala é uma projeção dos mesmos eventos persistidos,
não uma simulação decorativa.

**Implementado e verificado localmente:** o módulo persistente cria laboratórios isolados nos modos
research, backtest e paper; importa CSV por hash; impede duplicatas e ordem temporal inválida; gera
sinais apenas com linhas anteriores; calcula custos, slippage, drawdown e benchmark; e reproduz a
mesma execução pelo hash de dataset e configuração. O ledger paper tem idempotência, saldo único da
carteira, limites por ordem/posição, pausa e kill switch. `live_available` permanece falso por
construção e não existe adapter capaz de enviar ordem real nesta entrega.

Em 29/11/2026, uma prova local de recuperação paper matou o worker antes e
depois do commit SQLite. A retomada por chave idempotente produziu uma única
ordem por intenção, inclusive com o laboratório pausado após fill confirmado;
saldo, posição, recibos e eventos foram reconciliados em processo novo. A
operação agora usa transação imediata para leitura e escrita do ledger e
rejeita chave repetida com payload diferente. Este teste usa preços sintéticos
e não satisfaz o período futuro contínuo da trilha A2. Recibos em
`research/NARA_TRADING_PAPER_RECOVERY_2026-11-29.md`.

#### 7.28.2 Modos e progressão

1. **Research:** coleta e analisa dados; não produz ordens.
2. **Backtest:** reproduz estratégias em dados históricos versionados.
3. **Paper:** acompanha o mercado e simula ordens em tempo real, sem capital real.
4. **Live:** envia ordens a uma corretora somente após gates próprios, políticas da Fase 9 e
   habilitação explícita para o laboratório e a conta escolhidos.

A progressão não será automática por tempo de uso. Cada mudança de modo exige evidências e um gate
registrado. Pesquisa, backtest e paper poderão evoluir antes do módulo de políticas próprio; modo
live dependerá também da especificação e da validação da Fase 9.

#### 7.28.3 Componentes internos

- **Market Data Layer:** dados de mercado versionados, calendário, notícias e fundamentos;
- **Research Desk:** especialistas em técnico, fundamentos, macro, notícias e sentimento conforme o domínio;
- **Investment Committee:** compara propostas, registra divergências e produz decisão tipada;
- **Portfolio Engine:** calcula exposição, concentração, caixa e rebalanceamento de forma determinística;
- **Risk Guard:** valida limites e pode vetar qualquer proposta antes da execução;
- **Execution Adapter:** converte uma ordem validada para a API da corretora e reconcilia o resultado;
- **Trading Ledger:** preserva dado usado, decisão, ordem, execução, custo, posição e resultado;
- **Evaluator:** compara estratégia, benchmark, drawdown, risco, custos e estabilidade fora da amostra.

LLMs poderão pesquisar, argumentar e propor. Cálculos de posição, limites, saldo, risco, validação de
ordem e reconciliação serão determinísticos. O executor não receberá autoridade direta para ignorar
o Risk Guard. Uma mensagem de sucesso do modelo nunca substituirá o recibo da corretora.

Backtests deverão impedir vazamento temporal, registrar dataset e versão do código, incluir taxas e
slippage e comparar com benchmarks simples. Resultados de uma janela não comprovam vantagem. Paper
trading medirá comportamento em tempo real antes de qualquer avaliação de modo live.

### 7.29 Nara Reverse Engineering Lab

**Função:** investigar software e artefatos autorizados, explicar como uma função observada trabalha
e produzir reconstruções independentes sustentadas por evidências.

O laboratório será um módulo de domínio da Nara baseado no plugin oficial REA. O pacote instalado
fornece a skill `reverse-engineer-anything` e um servidor MCP fixado em `rea-agents@6.7.0`. Suas 207
ferramentas ficam atrás da busca sob demanda e não entram permanentemente no contexto do modelo.

Exemplo de uso:

> “Nara, analise este aplicativo Electron, descubra como a sincronização funciona, mostre as
> evidências e implemente uma versão compatível no nosso projeto.”

O Specialist Resolver identificará o tipo de alvo e combinará o REA com templates do Legião ou
skills da Nara, por exemplo especialistas em Electron, Android, binários nativos, redes, firmware,
arquitetura e testes. O modelo será escolhido pelo Model Capability Registry; REA fornece as
ferramentas e evidências, não outro agente líder.

Rotas principais:

- repositório com fonte completa: ferramentas normais de código, sem iniciar REA desnecessariamente;
- Electron/JavaScript ou .NET empacotado: inspeção estática do artefato;
- binário nativo: inventário e decompilação pelo Ghidra atualmente disponível;
- APK Android: inventário estático; análise profunda depende do adapter JADX configurado;
- firmware, captura de rede ou processo: provider específico e escopo declarado;
- comportamento em execução: captura separada que pode iniciar ou controlar o alvo;
- reconstrução: implementação nova ligada às evidências, limitações e testes de equivalência.

O padrão inicial será somente leitura: identificar formato, calcular hashes, preservar o artefato,
inventariar componentes e produzir um plano de investigação. Executar o alvo, anexar debugger,
injetar instrumentação, alterar dispositivo, instalar APK, acessar rede ou sobrescrever arquivo são
efeitos distintos e permanecerão visíveis no plano e nos recibos. Execuções não assistidas não
usarão essas operações interativas ou mutáveis.

Cada conclusão relevante apontará para uma evidência reproduzível: arquivo, endereço, função,
string, chamada, captura, hash ou comparação. Hipótese e fato observado terão estados diferentes.
O laboratório não alegará recuperar o código-fonte original; seu produto será compreensão técnica
e reconstrução própria adequada ao projeto da pessoa.

**Estado atual:** catálogo local corrigido para a origem pública real
repositório externo oficial registrado em `plugin-catalog/rea.yaml`, no commit fixado
`1690b63a...`; REA instalado, habilitado,
validado e descoberto pela Nara. O handshake MCP retornou servidor `rea` 6.7.0 e 207 ferramentas.
Análise nativa está disponível com Ghidra 12.1.4. O roteamento automático completo pelo Specialist
O roteamento automático e a projeção visual do laboratório agora estão implementados no Mission
Control. A prova local de 2026-11-22 executou `rea-agents@6.7.0` sobre fixtures próprias: o catálogo
reportou 207 ferramentas, a análise JavaScript foi concluída sem executar o artefato e o Ghidra
12.1.4 recuperou a função nativa `value * 7 + 3` a partir do binário Mach-O preservado por SHA-256.
Providers opcionais ausentes (Hopper, IDA, JADX e Kuna) continuam declarados como indisponíveis pelo
doctor e não são simulados como presentes.

## 8. Plugins e recursos opcionais estudados

Esses componentes não entrarão no core. Serão avaliados somente quando houver uma missão real que
justifique a integração.

| Área | Candidatos | Uso possível |
| --- | --- | --- |
| Browser estruturado | agent-browser, Browser Use, Playwright, Cua | navegação por DOM, acessibilidade ou ambiente isolado |
| Desktop | agent-desktop, Cua | controle de aplicativos por acessibilidade e visão |
| iOS | Baguette | simuladores, gestos, logs e device farm |
| Voz | Whisper, Parakeet, Realtime, LiveKit, Pipecat, PersonaPlex | STT, conversa full-duplex e TTS |
| Reuniões | Meetily e padrões semelhantes | captura, diarização, transcrição e resumo |
| Classificação | Laya ou modelo pequeno local | intenção, prioridade e decisões tipadas |
| Educação | OpenMAIC e cursos Hugging Face | aulas, exercícios e fixtures de avaliação |
| Vídeo | OpenFilm, Rea Video, MotionMaxxing | análise, edição e verificação de vídeo |
| Áudio | Earshot, SFX Kit e Foley Skill | análise, efeitos e sincronização |
| Avatar | LongCat Avatar | presença visual opcional |
| Arquitetura/CAD | Pascal e BenchUp | plugins de domínio |
| Jurídico | Advocacia Aberta e fontes oficiais | plugin jurídico com revisão profissional |
| Jogos | skills de Godot, Unity, Unreal e web | especialistas carregados sob demanda |
| Memória | provider atual, conceitos de Graphiti, Letta, Mem0 e GBrain | procedência, temporalidade e recuperação |
| Evals e transferência | PAST-Bench, Promptfoo e evals próprios | ganho entre sessões, controles com/sem experiência e regressões |
| Evolução de skills | DSPy/GEPA e candidato upstream de autoevolução | propor variantes e avaliar antes de promover |
| Consolidação de memória | padrões de Letta | revisão de experiências e organização em segundo plano |
| Execução durável | Temporal e conceitos de persistência do LangGraph | comparar com implementação local mínima, sem segunda autoridade de missão |
| Trading Lab | Aivy, Crewless Capital, AI Market Maker e AIRP | módulo opcional de pesquisa, backtest, paper e execução condicionada a gates |
| Reverse Engineering Lab | REA, Ghidra e especialistas do Legião | análise de artefatos, evidência e reconstrução independente sob demanda |

As referências são candidatas, não integrações já concluídas. A avaliação publicada do PAST-Bench
relata melhoria dependente de modelo e capacidade; seu uso não garante o mesmo ganho na Nara.
O README do candidato upstream de autoevolução declara a otimização de skills implementada. A inspeção
posterior identificou desacoplamento entre predictor otimizado e texto exportado da skill, com
correção proposta ainda aberta. O pacote é referência a corrigir e validar, não integração pronta.
Descrições de ferramentas, prompts, código e ciclo contínuo também exigem prova própria.

## 9. O que não será incorporado

- outro framework completo como autoridade concorrente sobre as mesmas missões;
- fontes de verdade concorrentes para as mesmas missões ou memórias; índices e projeções são permitidos;
- interface bonita sem backend real;
- centenas de skills carregadas em todo turn;
- loop infinito de LLM para parecer sempre online;
- treinamento de pesos como dependência das primeiras entregas;
- equipes maiores sem benefício observado frente ao baseline;
- promoção por melhora apenas nos exercícios usados durante a otimização;
- conclusão baseada somente no relato do executor;
- memória sem fonte ou validade;
- autoedição direta da instalação ativa;
- dependência obrigatória de um único provider.

## 10. Dados e armazenamento; privacidade em etapa posterior

Requisitos iniciais para continuidade e aprendizado:

- local-first quando possível;
- memória identificada por usuário, projeto, missão e agente para recuperação correta;
- originais pesquisáveis e resumos ligados às fontes;
- artefatos com hash, origem, produtor, versão e vínculo com a missão;
- exportação e backup do estado para recuperação;
- retenção de datasets, versões e resultados necessários para reproduzir avaliações;
- separação entre estado de execução, índices de busca e conjuntos de prova.

Os princípios de privacidade da versão 0.1 agora possuem implementação central: telemetria,
conteúdo sensível em traces, transcrição, biometria e câmera começam desligados; retenção de mídia
começa em zero; segredos são redigidos; configuração e exportação passam por ferramentas próprias.

## 11. Requisitos de confiabilidade

- intenção e chave estável persistidas antes de ações externas;
- deduplicação no destino quando suportada e reconciliação de efeitos incertos;
- estado `unknown` explícito quando não houver confirmação, sem repetição cega;
- confirmação do estado depois de cada escrita relevante;
- checkpoint em transições importantes;
- leases e heartbeats para workers;
- cancelamento propagado;
- limite de profundidade e orçamento por missão;
- recuperação depois de queda de processo ou máquina;
- não repetir ações confirmadas e medir duplicações em falhas injetadas;
- registrar limites de garantia em destinos sem deduplicação ou consulta conclusiva;
- versões de plano, skill, adapter e configuração associadas à execução e à retomada;
- artefatos endereçados por conteúdo;
- logs e traces navegáveis;
- verificação independente apoiada em medições externas e testes relevantes;
- versões e rollback para toda promoção;
- testes com perfil temporário, nunca com o estado pessoal do usuário.

## 12. Métricas do produto

### Resultado

- percentual de missões concluídas e verificadas;
- percentual de critérios sustentados por evidência;
- qualidade do artefato final;
- satisfação e correções pedidas pelo usuário.

### Continuidade

- taxa de retomada correta depois de interrupção;
- ações externas repetidas indevidamente;
- tarefas perdidas ou duplicadas;
- tempo de recuperação.

### Eficiência

- tempo por resultado;
- custo e tokens por missão;
- uso de modelos pequenos versus fortes;
- quantidade de contexto recuperado;
- paralelismo útil versus retrabalho;
- ganho de equipe frente a um agente sob orçamento equivalente;
- custo total incluindo estudo, consolidação e avaliação.

### Aprendizado

- memórias recuperadas corretamente;
- skills reutilizadas;
- melhoria medida depois de uma promoção;
- regressões e rollbacks;
- redução de intervenção humana em tarefas repetidas;
- ganho em tarefas novas, em sessões novas, com e sem experiência retida;
- proporção de lições salvas, recuperadas e aplicadas com evidência;
- lacunas detectadas, competências demonstradas e tempo até demonstração;
- custo de aquisição e manutenção de cada competência;
- regressões por domínio, variação entre tentativas e desatualização de skills.

## 13. Roadmap — autonomia e aprendizado primeiro

As fases definem prioridade de construção e dependências. Recursos existentes da base podem ser
usados antes de sua fase de ampliação, desde que verificados na missão consumidora. Interface
mínima, ferramentas reais e observabilidade acompanham o núcleo desde a Fase 1. Não é necessário
concluir frota, voz ou escritório visual para demonstrar autonomia e aprendizado.

### Fase 0 — Fundação e identidade Nara

- base v0.23.1 congelada, identidade, comando e estado próprios;
- arquitetura e contrato de entrega registrados;
- baseline permissivo migrado para o PDP versionado `observe_only`, sem regras adicionais.

**Situação:** base herdada e identidade Nara consolidada. Validações atuais da migração são
registradas separadamente, sem transformar capacidades planejadas em recursos prontos.

### Fase 1 — Autonomia operacional e continuidade

- missão, tarefas, eventos, recibos e artefatos mínimos, com contrato de conclusão;
- uma líder, supervisor e ferramentas reais de arquivos, terminal e navegador;
- Capability Router mínimo, reaproveitando adapters existentes;
- execução por eventos, agendamento mínimo e diagnóstico de falta de progresso;
- checkpoint, retomada, IDs estáveis e versões de execução;
- intenção persistida, idempotência e reconciliação de resultados `unknown`;
- verificação objetiva, avaliador independente e gate terminal;
- CLI ou visão mínima do Desktop para progresso e artefatos;
- decisão documentada sobre durabilidade local mínima versus infraestrutura pronta.

**Gate:** uma missão útil executa várias etapas; o processo cai em pontos predeterminados, inclusive
após um efeito externo e antes do recibo. Ao reiniciar, a Nara reconcilia o resultado e continua
sem duplicação nos destinos suportados. Onde não houver prova, preserva a incerteza. A conclusão é
sustentada por artefatos inspecionados e estado observado.

#### Fase 1B — Primeira experiência por voz junto da autonomia

- reaproveitar captura, pre-roll, interrupção, recuperação e WebRTC herdados;
- nome, estados de presença e frase “Ei, Nara” definidos;
- manter o detector legado identificado como legado até existir modelo acústico próprio;
- benchmark PT-BR do detector, ASR, turnos e TTS;
- comparar caminho herdado com Pipecat restrito à mídia;
- comandos falados ligados à mesma sessão e missão de texto;
- separar interrupção de fala, correção do pedido e cancelamento da missão.

**Gate:** chamar a agente, iniciar uma tarefa, interromper a fala, corrigir o pedido e consultar a
mesma missão. Reconexão não duplica a solicitação; a voz só anuncia resultados comprovados. O
reconhecimento “Ei, Nara” só é considerado pronto após seu teste acústico, não pelo nome do arquivo.

### Fase 2 — Memória e aprendizado mínimo entre sessões

- arquivo episódico, memória com fonte, validade, correção e busca híbrida;
- recuperação do original depois de compactação;
- Experience Ledger e consolidação mínima em segundo plano;
- extração de procedimento de missão real e skill candidata versionada;
- bancada inicial com desenvolvimento e prova reservada separados;
- comparação em sessões novas com e sem experiência, sob condições equivalentes;
- promoção ou rejeição da skill conforme transferência, custo e regressões.

**Gate:** a missão A termina após uma interrupção e gera uma lição. Em nova sessão, a missão B,
diferente dos exercícios de desenvolvimento, recupera e aplica a lição com ganho frente ao baseline.
Uma correção posterior substitui a informação antiga sem fazê-la voltar como atual. Repetições e
traces distinguem ganho de aprendizado de variação aleatória.

**Primeira demonstração integrada:** executar → interromper → retomar → verificar → aprender →
resolver outra tarefa. Este é o marco prioritário antes de ampliar equipes, frota ou interfaces.

### Fase 3 — Lacunas de competência, estudo e prática autônomos

- System Competence Registry, distinto do registro de modelos;
- fila priorizada de lacunas com origem, diagnóstico, impacto e orçamento;
- pesquisa em documentação e exemplos, com objetivo de aprendizado explícito;
- exercícios e prática em ambiente de teste com feedback observável;
- teste de transferência reservado e atualização da competência demonstrada;
- reavaliação quando ferramentas, ambiente ou procedimentos mudarem.

**Gate:** uma falha real gera uma lacuna; Nara pesquisa, pratica e resolve um caso novo que antes
não resolvia, sem receber a solução do teste. Se não houver ganho, registra a tentativa e mantém
a competência como não demonstrada, em vez de promovê-la.

### Fase 4 — Evolution Lab e Learning Fabric ampliados

- otimização de skills com GEPA, Agent Lightning Skill e DSPy opcional;
- validar identidade entre variante avaliada, exportada e recarregada; pacote upstream somente após correção;
- ingestão progressiva de documentos, sites, áudio e vídeo, com procedência;
- separação entre estudo, desenvolvimento e prova; baseline e regressões por domínio;
- ampliação gradual para prompts, roteamento, ferramentas, plugins e código;
- mudanças em ambiente isolado, promoção versionada, canário e rollback;
- custo e benefício de cada experimento registrados no ledger;
- treinamento de pesos como experimento futuro opcional, sem bloquear esta fase.

**Gate:** uma variante melhora tarefas novas sob condições comparáveis, sem regressão fora dos
limiares definidos antes do experimento. Uma regressão injetada provoca rollback e preserva o estado.
Uma tarefa em andamento mantém suas versões ou usa migração explícita.

### Fase 5 — Equipes dinâmicas e roteamento multimodelo

- Agent Registry e Agent Factory com poucos papéis necessários;
- Model Capability Registry e seleção por resultados medidos;
- Specialist Resolver em cada missão e nova subtarefa, sem delegação obrigatória para pedidos simples;
- Legião-Local indexado por competências e carregado somente para os workers escolhidos;
- seleção conjunta de template, LLM, ferramentas e orçamento, com recibo e fallback;
- delegação com entradas, saídas, dependências e integração verificáveis;
- roteamento em camadas e workers locais paralelos;
- comparação de equipe versus um agente, incluindo comunicação e retrabalho.

**Gate:** em tarefas representativas, a equipe apresenta ganho medido de qualidade ou tempo dentro
do orçamento acordado. Tarefas sem benefício permanecem com uma agente. Quantidade de workers ou
diversidade de modelos, isoladamente, não conta como sucesso. Em um conjunto com competências
distintas, o resolver encontra um especialista existente do Legião, escolhe o modelo por evidência,
explica a decisão e supera ou iguala o baseline sem catálogo dentro do orçamento definido.

### Fase 6 — Acesso ampliado a aplicativos e frota

- ampliar os adapters de desktop, apps e máquinas remotas;
- inventário de máquinas e competências por ambiente;
- fila, lease, heartbeat, cancelamento, artifact handoff e reclaim;
- reconciliação de efeitos na troca de worker e diagnóstico de incompatibilidade;
- iOS experimental e Android posterior conforme demanda real.

**Gate:** uma máquina cai durante uma missão e outra retoma com os artefatos e versões corretos.
Efeitos confirmados não são repetidos; operações incertas são reconciliadas conforme o contrato do
destino. Capacidades indisponíveis no novo ambiente produzem replanejamento ou bloqueio explícito.

### Fase 7 — Voz integrada à mesma autonomia

- detector treinado para “Ei, Nara”, português e streaming;
- interrupção de fala, reconexão e providers substituíveis;
- mesma missão e memória usadas pelo texto;
- acompanhamento de trabalho longo e modo reunião opcional.

**Gate:** iniciar por voz, continuar por texto, interromper e reconectar preserva a mesma missão e
não duplica a solicitação. O trabalho segue sem depender da conexão de áudio.

**Implementado e verificado localmente:** o bridge de voz vincula texto e voz à mesma missão,
persiste estados de presença e reconexão e distingue solicitação, correção, interrupção apenas da
fala e cancelamento explícito da missão. Os recibos preservam hash e tamanho, não a transcrição em
claro. A promoção do detector acústico “Ei, Nara” continua bloqueada pelo próprio gate desta seção:
ela exige o conjunto PT-BR reservado e a medição no hardware real, e não é anunciada como concluída.

### Fase 8 — Desktop completo e escritório visual

- canais, tarefas, agentes, artefatos, competências e fila de estudo;
- memória, custos, avaliações e Evolution Lab observáveis;
- escritório 2D ou mapa como projeção dos eventos reais;
- controles de acompanhamento independentes da janela aberta.

**Gate:** cada estado visual corresponde a um evento persistido; fechar e reabrir a interface não
interrompe missões nem perde o histórico de execução e aprendizado.

**Implementado e verificado localmente:** o plugin `Nara Office` projeta somente os stores canônicos
de Mission Control, competências, frota e Evolution Lab. Missões, tarefas, leases, recibos,
artefatos, verificações e lacunas vêm de estado persistido; listas vazias aparecem como vazias e não
geram agentes decorativos. A API autenticada, o manifesto, o frontend e o teste de ausência de dados
fictícios fazem parte do plugin, sem acoplamento novo no core. O build Web real foi produzido e
servido em `127.0.0.1:9119`; a API autenticada respondeu `200` e projetou a missão de aceitação
concluída com um artefato e uma verificação aprovada.
Uma primeira sala 2D na página nativa do Office mostra agentes dos leases reais
das missões em andamento, agrupados por identidade. O lease mais recente de cada
tarefa define o desk; um prazo `expires_at` vencido aparece `offline` sem mutar a
leitura da API. Reclaim pelo mesmo agente e substituição por outro surgem como
transições curtas somente quando há leases persistidos no mesmo `task_id`.
O contador soma agentes presentes únicos; missões concluídas e leases históricos
não criam personagens. Um feed autenticado projeta até 24 eventos reais
`tool.started`/`tool.completed` do ExperienceLedger, vinculados à missão e à
tarefa; associa o worker somente quando o lease é inequívoco e não expõe
argumentos, resultados ou IDs de sessão. Se o ledger ficar indisponível, as
missões continuam visíveis e a atividade é marcada como indisponível.
Na timeline e no registro da tarefa, ferramentas conhecidas recebem descrições
legíveis em português/inglês, preservando o nome técnico e o resultado registrado.
Uma chamada encerrada pode ter falhado ou ficar com resultado desconhecido;
o rótulo não indica sucesso da missão. Ferramentas não mapeadas mantêm um rótulo
genérico e seu nome original. Isso não atribui atividade atual às mesas: o feed
não identifica o lease de cada evento nem comprova execução neste instante.
Testes de store/API/UI, build e smoke Electron local cobrem perda de heartbeat,
reclaim e substituição. O teste usa hooks de produção e resultado de ferramenta
simulado localmente. Após diferentes workers assumirem a mesma tarefa, a
atividade antiga fica sem atribuição de worker quando o ledger não prova o
autor. O escritório ainda não prova animação completa nem autonomia irrestrita
no Desktop. Análise e limites:
`research/NARA_MANU_LITE_ASSESSMENT_2026-11-29.md`,
`research/NARA_OFFICE_ACTIVITY_2026-11-29.md` e
`research/NARA_OFFICE_LEASE_TRANSITIONS_2026-11-29.md`.
Ao clicar numa mesa real, o Office consulta no mesmo perfil autenticado o
lease persistido: missão/tarefa, presença, modelo, início, último heartbeat e
prazo. Logs recentes de ferramenta, recibos e artefatos vinculados são projeções
limitadas e sem argumentos, resultados, caminhos ou IDs de sessão. O consumo
agrega apenas chamadas do modelo vinculadas à tarefa; se faltar custo de alguma
chamada, o total aparece desconhecido. Esse histórico não atribui o trabalho a
um worker específico após substituição. Para novos runs Kanban, a admissão
registra a impressão digital e o tamanho do snapshot privado da política do
worker; o Office mostra apenas esse comprovante quando a sessão é atribuída
inequivocamente ao lease. Runs antigos ou sem prova seguem como indisponíveis,
e o texto do contexto não é enviado ao Office. O Office já oferece ações
versionadas da missão, reatribuição de tarefa não reivindicada e parada de um
run local identificado. A pausa da missão agora impede novas admissões e
revoga concessões de execução; efeitos já iniciados ainda exigem conciliação
antes da retomada. O Office Desktop e Web agora registram uma nota direta para o run
Kanban admitido e mostra respostas do worker no histórico canônico da tarefa.
O envio é idempotente e preso ao run; o recibo confirma persistência, não
leitura pelo worker. Para notas novas, um segundo recibo do mesmo run confirma
quando o canal `agent.steer` aceitou a mensagem; o Office mostra esse estado,
sem afirmar compreensão ou execução pelo modelo. Respostas novas do worker recebem
vínculo atômico ao run,
permitindo reabrir a conversa encerrada sem misturar tentativas. Respostas de
versões anteriores sem esse vínculo permanecem visíveis durante o run ativo,
mas não são atribuídas ao histórico fechado. Conversa para outros tipos de
worker e confirmação de leitura ainda exigem contrato próprio. Recibos:
`research/NARA_OFFICE_MISSION_PAUSE_2026-12-08.md`,
`research/NARA_OFFICE_CONTEXT_GRANT_2026-12-08.md` e
`research/NARA_OFFICE_WORKER_MESSAGES_2026-12-08.md`.
O cartão da missão também lista tarefas reais do Mission Store com estado,
título e dependências quando estes foram persistidos no pedido canônico.
Um lease atual liga a tarefa ao painel do agente correspondente; leases
liberados ou históricos não oferecem esse atalho. A projeção não cria tarefas,
não altera dependências e não atribui evidência antiga ao novo agente. O teste
da API canônica e o teste da página Desktop cobrem esse percurso; o quadro
não comprova autonomia geral do Desktop nem controle de reatribuição.
Artefatos de texto vinculados por receipt podem ser abertos em uma prévia
autenticada de até 64 KiB, após conferência do conteúdo, hash e caminho do
ArtifactStore. Outros tipos mostram apenas metadados, sem abrir caminhos locais.
O pacote macOS bundled do commit `00aa567` também abriu o Office e mostrou
uma missão criada pelo CLI no mesmo perfil descartável; o recibo e os limites
estão em `research/NARA_BUNDLED_MACOS_BUILD_00AA567_2026-11-29.md`.
Um novo pacote limpo do commit `7056d6c` validou no Electron uma lease vencida
como offline e a substituição pelo segundo worker, usando o estado persistido
criado pelo CLI e pelo runtime empacotados. As leases de smoke foram inseridas
para testar a projeção; não representam execução real dos modelos. Evidência e
hashes: `research/NARA_BUNDLED_MACOS_BUILD_7056D6C_2026-11-30.md`.
O build seguinte, `ce791cd`, inclui os detalhes clicáveis do Office e a ligação
do supervisor aos workers reais. Seu CLI e runtime empacotados passaram pelo
smoke com Qwen local: duas chamadas, resultado sintético correto e replay sem
duplicar task/lease, observados pela API autenticada. Essa rodada não reabriu a
GUI nem mediu ganho de equipe ou aprendizado. Hashes e limites:
`research/NARA_BUNDLED_MACOS_BUILD_CE791CD_2026-11-30.md`.

### Trilha opcional A — Nara Trading Lab

Esta trilha é um módulo consumidor do core, não uma fase obrigatória para declarar a Nara funcional.
Ela poderá avançar em paralelo depois que os contratos necessários de missão, eventos, memória e
verificação estiverem operacionais.

#### A1 — Pesquisa e backtest reproduzível

- plugin carregado sob demanda e primeiro adapter de dados;
- laboratório, universo de ativos, benchmark e orçamento persistidos;
- equipe mínima de pesquisa e comitê com saídas tipadas;
- datasets versionados, prevenção de vazamento temporal, taxas e slippage;
- relatório com benchmark, drawdown, exposição, estabilidade e limitações.

**Gate:** outra execução com o mesmo dataset, código e configuração reproduz o resultado dentro da
tolerância declarada. O relatório distingue retorno bruto, custos e benchmark e preserva as fontes.

**Estado:** gate local aprovado pelo teste reproduzível do módulo. A prova financeira fora da
amostra continua sendo uma avaliação por laboratório e não uma alegação de vantagem de mercado.

#### A2 — Paper trading contínuo

- ingestão em tempo real, agenda de mercado e posições simuladas;
- Portfolio Engine e Risk Guard determinísticos;
- reconciliação de ordens simuladas, pausas, retomada e kill switch;
- painel e sala visual alimentados por eventos reais do laboratório;
- avaliação em período futuro, não usado para escolher a estratégia.

**Gate:** o laboratório opera pelo período definido antes do teste sem capital real, respeita todos
os limites, reconcilia quedas e reporta desempenho líquido e falhas. Nenhuma ordem chega à corretora.

**Estado:** motor, ledger, limites, idempotência, pausa e kill switch estão implementados.
Quedas locais antes/depois de um fill paper foram reconciliadas sem duplicata. O período
futuro contínuo será medido quando uma fonte de cotações paper for configurada; nenhuma
ordem real é tecnicamente possível no módulo atual. Um segundo gate local selou
protocolo e feed sintético antes do primeiro tick, entregou cada cotação a
um worker novo sem importar dados futuros no banco paper, verificou agenda,
limite por ordem e replay idempotente. O resultado registra
`future_period_proven=false`: não substitui observação futura com feed real.
Recibos: `research/NARA_TRADING_PAPER_PROSPECTIVE_MECHANISM_2026-11-29.md`.

#### A3 — Execução live condicionada

- adapter de corretora validado em ambiente de teste;
- credenciais e conta isoladas por laboratório;
- limites por ordem, ativo, período, perda, exposição e concentração;
- aprovação, pausa, desligamento e auditoria conforme a política futura;
- rollout canário com capital e universo explicitamente limitados.

**Gate:** depende da Fase 9, de autorização explícita e de critérios financeiros e operacionais
definidos antes do canário. A existência de lucro em backtest ou paper não promove o modo live.

### Trilha opcional B — Nara Reverse Engineering Lab

Esta trilha começa com a integração REA já instalada e amplia a experiência como módulo nativo da
Nara. Ela não bloqueia as fases principais.

#### B1 — Artefatos estáticos e evidência

- manter REA fixado, habilitado e descoberto pelo runtime;
- rotear automaticamente entre código-fonte normal, JavaScript/Electron, .NET e binário nativo;
- usar Ghidra para uma fixture nativa e REA estático para uma fixture Electron/JavaScript;
- guardar hashes, plano, ferramentas chamadas, evidências e limitações como artefatos da missão;
- verificar uma conclusão repetindo a inspeção em sessão nova.

**Gate:** pedidos em linguagem natural escolhem a rota correta sem carregar todas as ferramentas;
duas classes de artefato produzem conclusões verificáveis e repetíveis, ligadas ao original.

**Estado:** gate local aprovado com fixture JavaScript/Electron e binário nativo próprio. O roteador
preservou hashes, selecionou REA estático e REA+Ghidra, e a análise externa repetível produziu
evidência sem modificar os originais.

#### B2 — Android, firmware e runtime controlado

- configurar e validar providers adicionais somente quando houver caso consumidor;
- separar inspeção estática, execução, debugger, instrumentação e modificação de dispositivo;
- integrar capturas de rede e processo ao Event Log e Receipt Store;
- impedir operações mutáveis em execuções não assistidas.

**Gate:** uma investigação de teste atravessa análise estática e observação controlada sem alterar o
artefato original; cada efeito possui recibo e o sistema recupera a sessão após interrupção.

**Incremento local de 29/11/2026:** a fixture binária própria passou por rota Nara e captura
REA 6.7.0 com hash preservado, saída e limpeza verificadas. O comparador marcou terminal,
interação, exit e filesystem como `unchanged`, mas cobertura de processos como `unknown`.
A recuperação local após queda do worker também foi exercitada: Evidence durável
foi validada e reconciliada em nova instância, com recibo confirmado e missão
concluída; sem Evidence, o recibo ficou `unknown` e a missão exigiu reconciliação,
sem segunda captura. Missão, Receipt Store e Event Log conservaram eventos idempotentes.
Um segundo incremento local inventariou em duas instâncias REA um ZIP próprio com
extensão `.apk`: rota `rea_android_static`, hashes internos verificados e original intacto.
Isso prova o contêiner, não Manifest/DEX nem execução Android; o provider profundo requer
JADX, e firmware requer Linux e Binwalk nesta versão REA. O gate B2 completo segue
pendente para Android profundo, firmware, destinos remotos e outros efeitos. Detalhes em
`research/NARA_REA_B2_LOCAL_CAPTURE_2026-11-29.md`,
`research/NARA_REA_B2_RECOVERY_2026-11-29.md` e
`research/NARA_REA_B2_ANDROID_FIRMWARE_AUDIT_2026-11-29.md`.

Um gate posterior executou o REA 6.4.0 atual com o provider JADX 0.7.1 em um
APK público real Appium ApiDemos v6.0.18, fixado por SHA-256. Em dois processos
por operação, a Evidence confirmou manifesto Android binário decodificado,
classe DEX e corpo Java do método `activityIntent`; a missão terminou com
recibo confirmado e o APK original permaneceu intacto. O ensaio prova apenas
essa análise estática nesta fixture. Assinatura, execução Android, splits,
bibliotecas nativas, firmware e B2 completo continuam pendentes. Código e
recibo: `evals/rea_android_deep_gate/` e
`research/NARA_REA_ANDROID_DEEP_AUDIT_2026-11-29.md`.

#### B3 — Reconstrução independente

- transformar evidências em especificação comportamental;
- implementar a função no projeto de destino sem copiar artefato não autorizado;
- comparar original e reconstrução por testes e casos observáveis;
- registrar incertezas e diferenças conhecidas.

**Gate:** uma função reconstruída passa por testes definidos antes da implementação e cada decisão
técnica importante aponta para evidência ou requisito próprio, não para suposição do modelo.

**Incremento local de 29/11/2026:** cinco casos CLI foram congelados antes da solução e
comparados com o binário próprio e uma reconstrução isolada, vinculada à Evidence REA B2.
Todos passaram. O original só expõe a transformação para a constante interna 5; entradas
adicionais foram comparadas somente com a interpretação estática. B3 geral segue pendente;
ver `research/NARA_REA_B3_RECONSTRUCTION_2026-11-29.md`.

### Fase 9 — Segurança e políticas próprias

- especificação própria de segurança, autoridade e permissões;
- módulo central de políticas, regras de confirmação e explicações;
- autenticação, proteção de segredos, isolamento de perfis e integrações;
- privacidade, telemetria, retenção, exclusão e exportação;
- testes de consistência em CLI, voz, gateway, subagentes e execução remota.

**Gate:** critérios serão definidos no documento separado desta fase. A implementação das regras
será comprovada em todas as superfícies antes de considerá-las prontas.

**Implementado e verificado localmente:** a especificação está em
`docs/NARA_POLICY_SPEC.md`. O PDP versionado oferece `allow`, confirmação exata de uso único e
`deny`, com explicação, promoção atômica e rollback. CLI, voz, gateway, subagente e frota produziram
a mesma decisão nas provas reservadas. Alvos dos recibos de política são hashes; recibos de efeitos
removem segredos. Telemetria, transcrição, câmera e biometria começam desligadas e a retenção de
mídia começa em zero. O perfil distribuído continua `observe_only`, sem regras adicionais e sem
recusas próprias, até o proprietário aprovar um conjunto de produção e os atores dos gateways/VPS
serem validados no ambiente de destino.

### Fase 10 — Produto distribuível e operação sustentável

- repositório, releases e instaladores próprios;
- atualização e rollback com compatibilidade de missões em andamento;
- documentação de usuário, diagnóstico e recuperação;
- backup e restauração de missões, memória, skills e avaliações;
- validação de instalação e atualização nas plataformas escolhidas.

**Gate:** instalar, atualizar, retomar uma missão e restaurar backup preserva o estado e as versões
necessárias. A distribuição pública usa também os critérios definidos na Fase 9.

**Implementado e verificado localmente:** a operação está documentada em
`docs/NARA_OPERATIONS.md`. O instalador e o updater existentes continuam sendo a autoridade; o
manifesto Nara acrescenta hashes do Mission Control, memória temporal, avaliações, documentação e
instaladores. A prova vertical cria uma missão em execução, memória, skill aprendida e resultado de
holdout, executa o backup/importador reais e confirma os quatro no perfil restaurado. Publicação e
assinatura não são executadas automaticamente; exigem autorização explícita e um commit limpo. A
validação Linux/VPS permanece um gate de ambiente até a máquina prometida ser fornecida. No macOS,
o gateway foi instalado como LaunchAgent e comprovado sob supervisão do `launchd`.

## 14. Riscos principais

| Risco | Resposta prevista |
| --- | --- |
| Muitas funções que não conversam | autoridade única de missão, contratos e testes verticais |
| Agente afirma que terminou sem terminar | verificador independente e gate terminal |
| Perda de contexto | estado fora do prompt, artefatos, memória com fonte e checkpoints |
| Ação externa duplicada ou incerta | intenção durável, deduplicação no destino e reconciliação de `unknown` |
| Custo excessivo | roteamento em camadas, orçamento e ledger |
| Centenas de skills degradam o agente | catálogo sob demanda e eval de admissão |
| Memória errada se torna verdade | fonte, validade, confiança, correção e `supersedes` |
| Autoevolução quebra o produto | versões por execução, isolamento, baseline, canário e rollback |
| “Aprender” apenas repete exercícios | sessões novas, prova reservada e controle com/sem experiência |
| Mais agentes aumentam custo e retrabalho | comparação com uma agente e delegação seletiva |
| Especialista ou LLM errado para a tarefa | resolução por competência observada, recibo da escolha, fallback e comparação com baseline |
| Verificador repete o erro do executor | priorizar medições objetivas e preservar `inconclusive` |
| Catálogo afirma capacidade não demonstrada | prova por ambiente, validade e reavaliação |
| Dependência de um provider | providers substituíveis e registry de capacidades |
| Interface vira apenas demonstração | dados somente de endpoints e eventos reais |
| Segurança de máquinas e integrações | especificação e validação separadas na Fase 9 |
| Conteúdo de estudo incorreto | procedência, verificação de fontes e teste de competência; regras de autoridade na Fase 9 |

## 15. Diferenciais esperados

1. **Missões que sobrevivem à conversa e ao reinício.**
2. **Conclusão comprovada por agente independente.**
3. **Equipe criada conforme a necessidade, com modelos diferentes.**
4. **Memória recuperável com fonte, validade e correção.**
5. **Acesso integrado a terminal, navegador, Desktop, voz e máquinas remotas.**
6. **Escritório visual refletindo trabalho real.**
7. **Aprendizado entre sessões desde as primeiras fases, ampliado depois para multimodal.**
8. **Evolução automática com baseline, canário e rollback.**
9. **Detecção de lacunas, estudo autônomo e competência demonstrada em tarefas novas.**
10. **Uma autoridade de missão, com infraestrutura substituível e sem estados concorrentes.**
11. **Segurança, privacidade e políticas próprias em módulo central versionado.**
12. **Módulos de domínio, como Trading Lab, que reutilizam a mesma autonomia sem inflar o core.**
13. **Legião usado como catálogo vivo, com especialista e LLM escolhidos por evidência.**
14. **Engenharia reversa integrada por REA, Ghidra e reconstrução rastreável.**

## 16. Definição de produto final

Nara estará pronta como produto quando uma pessoa puder:

1. chamar a agente por texto ou voz;
2. entregar uma missão de várias horas;
3. acompanhar agentes e tarefas em tempo real;
4. fechar a interface ou reiniciar a máquina;
5. voltar e encontrar a missão no estado correto;
6. receber um resultado com arquivos, fontes, custos e provas;
7. pedir explicação de cada decisão;
8. corrigir uma memória ou política;
9. reutilizar o que foi aprendido em uma missão nova, com ganho demonstrado;
10. identificar lacunas e acompanhar estudo, prática e prova de competência;
11. distinguir capacidades demonstradas de planos, hipóteses e tentativas sem ganho;
12. atualizar ou reverter o sistema sem perder o estado ou alterar silenciosamente missões em curso;
13. ativar módulos de domínio sem criar outra memória, outra líder ou outro produto desconectado;
14. entender por que um especialista e um modelo foram escolhidos para cada tarefa delegada.

## 17. Diretrizes de implementação

Estas diretrizes orientam o datasheet atualizado. Não representam implementação concluída nem
autorização de publicação, alteração de políticas ou execução de ações externas.

### Arquitetura e continuidade

- Manter Nara como núcleo e uma autoridade sobre cada missão.
- Permitir bibliotecas e infraestrutura durável sem uma segunda líder ou fonte concorrente de estado.
- Construir primeiro execução real, retomada, reconciliação, recibos, artefatos e verificação objetiva.
- Associar versões de plano, skill, adapter e configuração às execuções.

### Aprendizado e autonomia

- Entregar aprendizado mínimo entre sessões na Fase 2 e estudo ativo na Fase 3.
- Manter originais pesquisáveis, procedência, validade e correções de memória.
- Separar estudo, desenvolvimento e prova; avaliar transferência com e sem experiência retida.
- Manter registro das competências do sistema e fila priorizada de lacunas.
- Consultar Legião, skills e módulos antes de criar um especialista novo.
- Escolher template e LLM separadamente, usando resultados medidos da combinação completa.
- Registrar a justificativa do roteamento e atualizar sua evidência após verificação.
- Expandir para multimodal e evolução do sistema após provar o ciclo mínimo.
- Tratar treinamento de pesos como linha futura opcional.

### Escala, acesso e interfaces

- Priorizar adapters observáveis de API, terminal, DOM e acessibilidade.
- Ampliar equipes e modelos somente quando houver ganho medido.
- Construir frota depois do ciclo de continuidade e aprendizado.
- Manter voz e texto ligados à mesma missão; escritório visual projeta eventos reais.
- Permitir fechar a interface sem interromper o trabalho.
- Implementar domínios especializados como plugins consumidores dos contratos do core.
- Manter pesquisa, backtest, paper e live como modos distintos no Trading Lab.

### Evolução, segurança e produto

- Avaliar mudanças em ambiente separado, com baseline, versões e rollback.
- Deixar segurança e políticas próprias para a Fase 9, em especificação separada.
- Manter confiabilidade de execução e integridade do estado desde a Fase 1.
- Preparar distribuição própria na Fase 10, após os gates aplicáveis.

## 18. Decisões de produto consolidadas

| Tema | Decisão para implementação |
| --- | --- |
| Nome | Nara; nome técnico `nara`, pacotes `nara_*`, variáveis `NARA_*` |
| Estado e projeto | `/Users/fate/Desktop/Nara`; estado por perfil em `~/.nara` |
| Ativação | “Ei, Nara”; detector próprio a treinar e validar |
| Personalidade | Próxima, calma, objetiva e clara; português brasileiro como experiência inicial |
| Líder e especialistas | Nara é a líder; workers são identificados pelo papel e pela missão |
| LLM de raciocínio | Serviço substituível por provider; memória e missões pertencem ao runtime Nara |
| Áudio inicial | Local no Mac como caminho prioritário; cloud opcional por adapter |
| Voz e aprendizado | Prova mínima de voz na Fase 1B; aprendizado entre sessões na Fase 2 |
| Modelos de áudio | Baselines e finalistas da seção 21; escolha operacional determinada pelo benchmark |
| Primeiro sistema | macOS e Apple Silicon; Windows preservado no código e validado antes de distribuição |
| Canais | CLI e Desktop primeiro; gateways existentes reaproveitados conforme missão consumidora |
| Primeira frota | Uma máquina local; inventário e expansão após continuidade e aprendizado |
| Interface | Nara Office funcional como projeção autenticada do estado canônico; animações futuras não criam um segundo runtime |
| Especialistas | Resolver consulta Legião, skills, módulos e competências; escolhe template e LLM por resultados medidos |
| Trading Lab | Plugin opcional; pesquisa e backtest primeiro, paper depois e live somente após gates e Fase 9 |
| Reverse Engineering Lab | REA oficial como ferramenta; Ghidra atual para nativos; demais providers somente por demanda validada |
| Segurança e políticas | PDP e privacidade implementados; perfil inicial `observe_only`, regras futuras exigem promoção explícita |
| Distribuição | Repositório, documentação Pages e instalador de fonte públicos; instaladores assinados e feeds ainda dependem dos respectivos gates da Fase 10 |

Credenciais, orçamento, máquinas adicionais e contas de mensageiros são parâmetros de instalação,
não pendências da arquitetura. A primeira prova usa arquivos locais e destinos de teste; limites
numéricos de custo e latência são declarados por experimento, antes da execução. As políticas de
retenção e autoridade continuam reservadas ao documento próprio da Fase 9.

## 19. Próxima entrega e critério de prioridade

A documentação, o manifesto e o pacote local foram registrados. O repositório,
o site Pages e seus catálogos foram validados por HTTP em 2026-11-25. Existem
implementações e provas locais em várias fases, mas isso não encerra as Fases
1 a 10 nem todos os gates do contrato.

As fixtures preparadas demonstraram execução, interrupção, retomada, entrega
de evidências e o fluxo de extração e avaliação de procedimentos. Os estudos
ZIP com LLM real tiveram ganho no painel específico (2/4 → 4/4), sem
confirmação no canário disjunto (2/3 → 2/3, com regressão em um caso); não
houve promoção de skill nem ganho geral demonstrado. Recibos:
`research/NARA_ZIP_NATIVE_CANARY_V1_GATE_2026-11-29.md` e
`research/NARA_ZIP_LOCAL_RECEIPT_AUDIT_2026-11-30.md`. Portanto aprendizado autônomo eficaz
continua um requisito em aberto, junto com ganho mensurável de equipe,
isolamento dos workers convencionais e autonomia geral no Desktop.
Um piloto local em 07/12 confirmou que o gateway cria e executa um estudo
automaticamente a partir de um gap observado. O candidato empatou com o
baseline nos quatro casos reservados (delta médio 0,0), então foi rejeitado
sem ativação. Recibo: `research/NARA_BACKGROUND_STUDY_LOCAL_PILOT_2026-12-07.md`.
No painel ZIP v12, uma candidata Cloud acertou a prática e melhorou o caso de
transferência (0/1 → 1/1), mas o orçamento de chamadas impediu pontuar o
canário. Um canário novo v13 também ficou sem nota após HTTP 502 do backend
Cloud. Nenhuma skill foi promovida; ganho generalizado permanece sem prova.
Recibos: `research/NARA_ZIP_V12_CLOUD_EXECUTOR_RESULT_2026-12-07.md` e
`research/NARA_ZIP_V13_CANARY_RESULT_2026-12-07.md`.
Um novo painel estruturado local em 03/12 completou dois casos com a equipe
real, mas empatou a qualidade direta (1,0/1,0 e 0,0/0,0) usando mais tempo e
tokens; o segundo par devolveu JSON em Markdown, inválido no contrato estrito.
Recibo e limites: `research/NARA_DYNAMIC_TEAM_STRUCTURED_V3_2026-12-03.md`.
Um painel v4 pré-registrado tentou comparar a Nara direta com dois filhos sob
o mesmo teto agregado de saída e prazo, usando Qwen 3.5 4B local. Os dois
primeiros pares esgotaram suas reservas de saída antes de gerar uma resposta
avaliável; os quatro pares restantes não foram executados. O proxy mediu seis
chamadas, enquanto o ledger da Nara registrou zero nesse caminho de falha.
A qualidade e a vantagem de equipe permanecem sem nota. Recibo:
`research/NARA_TEAM_BUDGET_V4_STOPPED_2026-12-04.md`.

Em 06/12, um piloto com `gemma4:31b` na Ollama Cloud mediu dois pares válidos
sob limites iguais de saída, entrada mais saída e prazo. A execução direta e a
equipe acertaram 6/6 critérios; a equipe levou 8,780 s e 12.167 tokens,
contra 6,081 s e 3.856 tokens da execução direta. O piloto não demonstrou
ganho de equipe e não promoveu o roteamento para equipe. Pré-registro,
resultados e limites: `research/NARA_TEAM_CLOUD_EXPANDED_PREREGISTRATION_2026-12-06.md`
e `research/NARA_TEAM_CLOUD_EXPANDED_RESULT_2026-12-06.md`.

O gate canônico chat → missão → Kanban → worker foi ampliado com uma queda após
`write_file` e antes da confirmação do recibo. Na fixture determinística,
o supervisor confirmou o arquivo por SHA-256 após reiniciar, o mesmo cartão
foi retomado, houve uma única escrita e a missão terminou com verificação
independente. `evals/mission_worker_gate/README.md` descreve o ensaio. Isso
cobre esse ponto de queda local; outras operações e a recuperação de queda
com LLM real ainda exigem prova.

Um ensaio isolado com `gpt-oss:120b-cloud` percorreu chat → missão → cartão
Kanban → worker → arquivo → verificação independente e terminou `completed`
em 12,4 s, com uma escrita confirmada. Consumiu duas chamadas do chat e
quatro do worker (41.488 tokens de entrada e 571 de saída informados pelo
Ollama). O viewer controlou explicitamente a automação do chat para caber no
orçamento; a continuação autônoma do chat e uma queda real durante esse ensaio
não foram medidas. Recibo e limites:
`research/NARA_MISSION_WORKER_OLLAMA_CLOUD_2026-12-06.md`.

Outro ensaio local do WP-05 usou Chromium real e um destino HTTP controlado:
o worker Kanban fez um POST, caiu com `SIGKILL` antes de assentar o recibo,
e o gateway reiniciado deixou a missão `needs_input`. Após leitura do destino
por browser e conferência independente do contador, o recibo foi confirmado;
um segundo run do mesmo cartão leu o estado, terminou sem outro POST e recebeu
verificação `pass`. As escolhas do modelo foram determinísticas e apenas uma
posição de queda foi exercitada. Sites arbitrários e a mesma recuperação com
LLM real continuam abertos. Recibo e limites:
`research/NARA_BROWSER_KANBAN_CRASH_GATE_2026-12-06.md`.

Para missões com teto monetário, o Kanban agora admite somente uma rota
`custom` de Chat Completions cujo custo máximo por requisição inteira foi
declarado pelo operador. O gateway reserva esse máximo de forma atômica nos
contadores da missão e do worker antes de cada POST; perda de resposta não
reembolsa a reserva. Dois workers concorrentes respeitaram um teto compartilhado,
e uma queda após o envio manteve a reserva até a nova tentativa, sem segundo
POST. A prova usa servidor HTTP local com custo fixo simulado, não uma fatura
externa. A líder agora reserva chamadas da rota principal e do avaliador de
objetivo no mesmo contador da missão após o vínculo; um pedido direto com
objetivo, critério e teto explícito reserva antes da primeira inferência.
Um pedido mediado pelo modelo com teto explícito e entrada durável agora reserva
a primeira chamada sob o ID futuro da missão. Se a líder criar a missão, o
mesmo contador segue ativo; se não criar, a proposta é abandonada sem liberar
a reserva já consumida. Sem ID durável ou contrato de rota, a inferência é
bloqueada antes do POST;
uma segunda missão com teto na mesma conversa agora recebe um contador próprio
e preserva as reservas da anterior, inclusive após migração do banco legado;
o início de missão no chat agora pode persistir um `budget_usd` explícito e
rejeita repetição com teto alterado; um worker Kanban real consome esse teto.
Um pedido direto com objetivo, critério e `Orçamento máximo: US$ ...` em entrada
durável registra esse teto antes da primeira inferência, com replay idempotente;
isso agora reserva a primeira chamada da líder quando há contrato de custo
máximo por requisição para a rota usada.
O Office Web e Desktop mostram o teto contratado, as reservas persistidas e o
saldo disponível para novas reservas no ledger compartilhado. O painel distingue
ledger ainda não aberto, indisponível e inconsistente; nunca transforma ausência
de leitura em gasto zero. Esses valores são reservas conservadoras, não cobrança
efetiva. Custos de ferramentas ainda não estão cobertos.
Um piloto da instalação local com perfil isolado e `qwen3.5:4b` confirmou
chamadas reais de terminal e leitura, retomada da mesma sessão e o arquivo final
de 16 bytes conferido fora da Nara. Um gateway antigo, mantido vivo após a
atualização do checkout, causou falha em todas as ferramentas até ser
reiniciado; `nara gateway status` agora avisa quando o commit do processo difere
do checkout. O primeiro resultado tinha quebra de linha extra e a correção
exigiu mais de um turno. Recibo: `research/NARA_LOCAL_PILOT_2026-12-06.md`.
Outro piloto no perfil isolado executou Mission Control → Kanban → worker local
→ arquivo → artefato → verificação → `completed`. O primeiro worker escreveu
texto extra; o operador criou a tarefa de correção e conferiu os bytes fora da
Nara. A consolidação produziu um candidato de memória inativo, sem ganho
medido. O verificador agora aceita um SHA-256 esperado para critérios de arquivo
determinísticos; sem ele, a integridade do artefato não comprova o conteúdo do
critério. Recibo: `research/NARA_LOCAL_MISSION_WORKER_PILOT_2026-12-06.md`.
O worker de missão agora recebe uma concessão persistida do Mission Store para
perfil, quadro, cartão e run exatos. A ativação exige a concessão e o marcador
do owner; cancelamento ou substituição do run revoga a concessão, e recibos
pendentes impedem nova admissão. A prova local inclui concorrência com
cancelamento, reinício e o fluxo vertical com arquivo verificado. A reserva
monetária ainda reside no SessionDB. Antes de cada POST contratado, a reserva
do worker agora bloqueia a linha da missão e valida a concessão atual na mesma
transação do contador; cancelamento concorrente espera a reserva terminar, e
uma reserva posterior ao cancelamento é negada. Kanban e chamadas externas
ainda não compartilham essa transação, portanto o gate geral segue aberto.
Antes de despachar uma ferramenta do worker Kanban, Mission Control também
grava a intenção com o ID exato do run e do claim sob a trava do Mission Store.
Uma tentativa repetida ou posterior ao cancelamento não chega à ferramenta;
recibos já iniciados continuam conciliáveis. A chamada externa entre intenção
e observação ainda pode competir com um cancelamento posterior.
Detalhes em `research/NARA_MISSION_DISPATCH_ADMISSION_GAP.md`.
Modelos cobrados por token seguem indisponíveis no worker de missão com
`budget_usd`. `goal_mode` exige contrato próprio para o julgador auxiliar
`custom` Chat Completions; essa chamada reserva no mesmo teto do worker e da
missão. Rotas auxiliares sem contrato e threads sem contexto são negadas.
Comandos e HTTP
arbitrários de ferramentas não passam pelo ledger monetário.
Contrato e limites: `docs/NARA_MISSION_REQUEST_COST_CONTRACTS.md`.

Um reteste com Ollama Cloud concluiu uma missão simples após HTTP 401 do
primário: `gpt-oss:120b-cloud` escreveu e releu o arquivo, os recibos e o
artefato passaram na verificação independente, e o estado final foi
`completed`. A prova cobre uma rota e um arquivo; custo monetário, seleção
geral de modelo e retomada após queda seguem abertos. Recibo e protocolo:
`research/NARA_PROVIDER_FAILOVER_MISSION_RESULT_2026-12-06.md`.

O detector acústico “Ei, Nara” ainda exige dados humanos PT-BR e medição no
hardware real. Essas provas locais e as lacunas de execução descritas nas
respectivas seções precedem uma declaração global de pronto. Instalação e
failover em VPS/SSH ficam para a etapa posterior solicitada pelo usuário;
contas externas, assinatura/notarização e paper em dados futuros mantêm seus
próprios gates. Cada resultado deve voltar ao mesmo Mission Control, Event
Log, Receipt Store, memória e Nara Office.

## 20. Referências para implementação

Fontes consultadas na análise de 2026-11-17. Descrevem referências externas, não validação do código
Nara. Versões e compatibilidade deverão ser verificadas quando cada integração for construída.

- [Procedência da base](UPSTREAM_PROVENANCE.md): origem, commit e licença.
- [Letta — Memory & dreaming](https://docs.letta.com/configuration/memory): consolidação em segundo plano.
- [LangGraph — Persistence](https://docs.langchain.com/oss/python/langgraph/persistence): persistência e retomada.
- [LangGraph — Fault tolerance](https://docs.langchain.com/oss/python/langgraph/fault-tolerance): retries, efeitos externos e resultado desconhecido.
- [Temporal — Activity Definition](https://docs.temporal.io/activity-definition): execução durável, retries e idempotência no destino.
- [DSPy — GEPA](https://github.com/stanfordnlp/dspy/blob/main/docs/docs/api/optimizers/GEPA/overview.md): otimização de componentes textuais com feedback de execução.
- Candidato upstream de autoevolução, identificado na pesquisa técnica: referência de otimização de skills, com outros alvos ainda planejados no README consultado.
- [PAST-Bench — artigo](https://arxiv.org/abs/2608.04003) e [código](https://github.com/Gen-Verse/PAST-Bench): avaliação longitudinal e comparação com/sem experiência.
- [Anthropic — Multi-agent research system](https://www.anthropic.com/research/multi-agent-research-system): benefícios, custos e limites de equipes de agentes.
- [Aivy](https://github.com/jmgomezl/aivy): referência de escritório visual, contas de agentes, limites de gasto e eventos verificáveis.
- [Crewless Capital](https://github.com/enuno/crewless-capital): separação entre artefatos analíticos de LLM e serviços determinísticos de risco, carteira e execução.
- [AI Market Maker](https://github.com/olaxbt/ai-market-maker): mesas especializadas, veto de risco, backtests, benchmarks e rastreabilidade.
- [AIRP](https://github.com/Aditya083103/AIRP---Autonomous-Investment-Research-Platform): comitê multiagente, contraditório e visualização do fluxo de análise.
- [REA — Reverse Engineer Anything](https://github.com/morluto/rea): MCP, CLI, evidências e fluxos de investigação de artefatos e comportamento.
- REA externo fixado em `plugin-catalog/rea.yaml`: pacote portátil, skill adaptada e servidor REA fixado para o runtime da Nara.

## 21. Componentes selecionados e contratos de integração

As decisões abaixo fecham a direção técnica. Uma seleção para benchmark não equivale a recurso
pronto. Cada incorporação usa plugin, adapter, provider ou serviço com consumidor real; o núcleo
Nara permanece a autoridade sobre sessão, missão, memória, efeitos e conclusão.

### 21.1 Presença e voz

| Camada | Direção escolhida | Alternativa e prova |
| --- | --- | --- |
| Presença | Estados `armed`, `listening`, `thinking`, `speaking`, `followup`, `reconnecting` e `mic_unavailable` | Estado deriva da captura e da missão reais |
| Nome | Adapter pyopen-wakeword existente com detector próprio “Ei, Nara” | Sherpa/micro-wake-word se o benchmark justificar; idioma do modelo é verificado |
| Mídia | Reutilizar o caminho herdado e comparar Pipecat como serviço restrito à voz | LiveKit é alternativa; evitar duas autoridades de conversa |
| Início e fim de fala | Silero VAD + Smart Turn como primeiro protótipo | Fim de turno sem cortar hesitações, com avaliação PT-BR |
| ASR no Mac | Whisper por MLX/whisper.cpp como baseline | Qwen3-ASR como finalista comparativo |
| TTS no Mac | Kokoro como baseline leve; Qwen3-TTS 0.6B como primeiro finalista | VoxCPM2 e OmniVoice depois, se houver ganho; Piper como fallback avaliado |
| Full duplex local | Haru em experimento separado | Modelo base de pesquisa; exige ponte e fidelidade ao backend antes de promoção |
| Cloud opcional | Adapter GPT-Live já presente como caminho comparativo | Backend permanece escolhido separadamente; não torna cloud uma dependência |

A presença e o áudio podem continuar enquanto a Nara trabalha numa missão. O fluxo mantém IDs de
sessão, turno, missão, delegação e geração de áudio. Uma interrupção invalida áudio atrasado sem
repetir a tarefa. “Pare de falar” interrompe reprodução; “cancele a missão” é uma transição distinta.
Correções atualizam a tarefa existente e preservam efeitos confirmados.

A frase configurada não certifica o modelo. O runtime não carrega um detector de outra identidade
como se fosse Nara. O detector próprio só será promovido após exemplos positivos e negativos em
português.

### 21.2 Continuidade e operação

Reusar goals, Kanban, SessionDB, scheduler, delegação, captura e verificador atuais. O Mission
Control acrescenta contrato de missão, eventos e referências a esses componentes. Comparar execução
durável mínima local com Temporal quando sua infraestrutura compensar; nenhum motor adicional vira
uma segunda líder. Extrair os padrões de progresso incremental e passagem de contexto dos
harnesses de longa duração da Anthropic.

O verificador recebe evidências diretamente, não somente o relato do executor. Arquivos devem ser
reabertos, programas executados e destinos consultados conforme o critério. O recebimento local de
um resultado não substitui reconciliação de uma operação `unknown`.

O Capability Router compara agent-browser, Browser Use, agent-desktop e Cua por tarefa. CLI-Anything
é candidato para aplicações de domínio. OpenHands pode ser worker especializado, quando houver
consumidor e benefício medido. Equipes e frota dependem de ganho frente a uma agente.

### 21.3 Memória, prática e evolução

A primeira melhoria usa o mesmo LLM e muda fatos ou procedimentos. Experience Ledger conecta
resultado observado, lição, skill, reuso e avaliação. System Competence Registry mede a competência
da Nara inteira e alimenta a fila de lacunas: falhar → diagnosticar → estudar → praticar → provar
em tarefa nova. OpenMAIC contribui com o método pedagógico, sem trazer outro runtime.

A memória atual é o baseline. Hindsight é o primeiro candidato de memória de experiência; Letta
inspira consolidação; Graphiti atende relações temporais se a demanda justificar. Mem0 e OpenViking
ficam como comparativos. Escolher uma autoridade para cada informação, sem instalar todas essas
memórias em paralelo. Lossless Claw e Headroom fornecem padrões de contexto recuperável, adaptados
à fonte de verdade da Nara.

GEPA e Agent Lightning Skill orientam o Evolution Lab. Variantes devem mudar o artefato que será
exportado, recarregado e usado no runtime real. O pipeline upstream de autoevolução fica condicionado
à correção e à prova desse vínculo. DGM e Darwinian Evolver são referências posteriores para código.
Treinamento de pesos permanece um experimento separado, opcional.

O catálogo Legião-Local alimenta templates privados de competências, carregados sob demanda. Suas
91 instruções não são 91 workers em execução. Materiais EVE, o projeto legado, JARVIS-Kit e pesquisas
anteriores fornecem partes e contratos; o núcleo Nara continua único.

### 21.4 Memory Gateway e Trading Lab

O Nara Memory Gateway será a fronteira de interoperabilidade da memória. MCP e API serão projeções
do armazenamento canônico, com autenticação e permissões adicionadas na Fase 9. Clientes externos
podem buscar, recuperar originais e propor alterações; somente o pipeline da Nara promove memória
durável. Toda recuperação relevante gera recibo com consulta, filtros, itens, versões e fontes.

O Trading Lab será distribuído como plugin de domínio e serviço opcional. Seu manifesto declarará
adapters, modelos, dados, corretoras e modos disponíveis. O plugin consome APIs publicadas do core;
o core não importa o Trading Lab. Estado financeiro detalhado fica no serviço do laboratório, com
referências nos eventos, recibos e artefatos canônicos da missão.

Padrões selecionados para protótipo:

- escritório e atividade financeira observável inspirados no Aivy, sem presumir sua arquitetura;
- artefatos tipados e separação determinística de risco e execução do Crewless Capital;
- Risk Guard, benchmarks e rastreabilidade do AI Market Maker;
- comitê, contraditório e fluxo ao vivo do AIRP;
- Mission Control, memória, verificador, evolução e escritório visual permanecem da Nara.

O primeiro consumidor será um laboratório de pesquisa/backtest com dados públicos ou de teste. Um
adapter de paper trading será o segundo. Nenhum adapter live será requisito do primeiro release e
nenhuma credencial real será necessária para provar a arquitetura.

### 21.5 Specialist Resolver, Legião e REA

O Specialist Resolver será uma etapa do planejamento, não um novo agente permanente. Ele recebe o
contrato de tarefa e consulta índices leves antes de qualquer instrução extensa entrar no prompt.
O índice do Legião conterá identificador, competências, entradas, saídas, ferramentas, modalidades,
pré-condições, domínio, custo esperado, versão e resultados observados. O texto completo do template
será carregado somente depois da seleção.

A escolha do LLM será independente do template. Model Capability Registry fornecerá resultados por
tipo de tarefa; System Competence Registry fornecerá resultados da combinação completa. O resolver
produzirá candidatos e uma decisão tipada. Agent Factory materializará o worker, e Mission Control
continuará dono da missão. Experience Ledger atualizará a evidência para roteamentos futuros.

Contrato mínimo de decisão:

```text
tarefa + critério de conclusão
  -> competências e ferramentas necessárias
  -> candidatos do Legião, skills e módulos
  -> modelos capazes e disponíveis
  -> estimativa de ganho, custo e latência
  -> execução direta | especialista | pequena equipe
  -> recibo da seleção
  -> resultado verificado
  -> atualização da competência observada
```

REA é o primeiro exemplo concreto desse contrato. Uma tarefa sobre artefato empacotado ativa a
skill `reverse-engineer-anything`; o tipo de alvo restringe as ferramentas; o especialista do
Legião fornece método e conhecimento de domínio; o modelo escolhido raciocina sobre a evidência;
e a Nara integra, verifica e preserva o resultado. Para um repositório com fonte completa, o mesmo
resolver evita REA e usa as ferramentas normais de código.

O pacote REA permanece fora do core em `~/.nara/plugins/rea`. Sua origem e commit ficam registrados
no catálogo, e seu MCP é descoberto pela infraestrutura portátil de plugins. A Nara não mantém uma
cópia própria das 207 ferramentas nem codifica nomes específicos no loop central.

## 22. Aceitação da voz e do aprendizado

Metas iniciais propostas para calibrar no Mac M4 de 24 GB, não medições já obtidas:

| Prova | Critério de início |
| --- | --- |
| Detector “Ei, Nara” | Pelo menos 100 chamadas em cenários definidos; alvo de 95% de detecção |
| Falsos disparos | Pelo menos 8 horas de negativos; alvo de até 1 disparo no conjunto, sem extrapolar garantia estatística |
| Interrupção | 50 casos, preservando o começo da fala; medir p50/p95 de detecção e silêncio do bot |
| Primeira resposta curta | Alvos iniciais: p50 até 1,2 s e p95 até 2,5 s após fim de fala, no perfil avaliado |
| Parada da fala | Alvo inicial p95 até 400 ms após começo de interrupção detectável |
| Português | Nomes, valores, horários, números, hesitações e comandos longos; separar erros críticos do WER médio |
| Recuperação | Queda de áudio, sleep/wake e troca de microfone não duplicam pedidos nem perdem missão |
| Aprendizado | Tarefa A gera lição; nova sessão B reservada melhora frente ao controle sem experiência |
| Evolução | Variante exportada é a avaliada; regressão injetada provoca rollback e preserva estado |
| Memory Gateway | Dois clientes recuperam a mesma memória válida e o original; correção substitui a versão anterior sem apagar o histórico |
| Trading backtest | Dataset, código e configuração versionados reproduzem resultado; taxas, slippage e benchmark aparecem separados |
| Trading paper | Período futuro definido previamente, zero ordens reais, limites respeitados e quedas reconciliadas sem duplicação |
| Trading live | Fora do primeiro release; exige Fase 9, autorização explícita, canário limitado, kill switch e recibo da corretora |
| Especialista do Legião | Tarefas distintas recuperam poucos candidatos, carregam somente o escolhido e registram o motivo da escolha |
| Especialista + LLM | Modelo escolhido por capacidade observada; fallback funciona e a combinação é comparada ao baseline direto |
| REA discovery | Plugin habilitado aparece como MCP portátil; handshake informa REA 6.7.0 e 207 ferramentas |
| REA estático | Fixture Electron/JavaScript e fixture nativa geram evidência reproduzível sem alterar o original |

CPU, memória, energia, inicialização e custo total entram nas comparações. A bancada separa estudo,
desenvolvimento e prova reservada, mantém condições equivalentes e registra resultados negativos.

Referências e decisões detalhadas: `research/AUDITORIA_VOZ_AUTONOMIA_APRENDIZADO_2026-11-17.md`,
`research/OPEN_SOURCE_CANDIDATES_2026-11-17.json` e
`research/IMPLEMENTATION_BACKLOG_2026-11-17.json`. O roteiro definitivo deste datasheet prevalece
sobre cronogramas históricos; as provas de aceitação determinam a disponibilidade de cada recurso.
