# `manu-lite`: comparação e incremento visual da Nara

Fonte examinada: `thiagomurtasoares/manu-lite` no commit
`673830ce6a46feb8b019e35fe22e863cac2558b1` (27/11/2026).
O `README.md` separa a versão aberta do produto GuildaHub: a aberta planta
persona sobre Hermes, inclui seis papéis textuais e o escritório, mas **não**
oferece voz integrada nem orquestração automática do time. Esses dois itens
são descritos como recursos do produto externo, não como código desse repo.

O `escritorio-ia` é um fork MIT do Habblaud (com `LICENSE-habblaud`). Seu
`HermesWatcher` abre `state.db` somente para leitura, consulta sessões/mensagens
a cada 2 segundos e traduz chamadas de ferramentas em atividades da engine
visual. Uma ID fixa reúne a personagem principal entre canais; especialistas
com alguns nomes conhecidos são agrupados por título. O frontend visual e a
fonte Hermes formam uma segunda aplicação Node/Docker, não um módulo de
Mission Control. O código de ditado herdado grava no navegador e usa Whisper
local quando disponível; isso não é a conversa full-duplex com wake word
prometida para o produto externo.

A Nara já possui bridge de voz, delegação real e `Nara Office` lendo o estado
autenticado de Mission Control. A lacuna concreta era a página nativa do Office:
ela mostrava apenas contadores e cartões de missão. Foi acrescentado um mapa
2D pequeno à página existente, sem copiar engine ou arte da Manu/Habblaud e
sem criar outro banco ou watcher. O mapa deriva cada renderização das missões
atuais: uma mesa da Nara mostra a quantidade de missões em andamento; só
leases `claimed`/`active` de missões em andamento geram mesas de workers.
Um mesmo `worker_id` tem uma mesa mesmo com várias tarefas; leases encerrados
e missões concluídas não criam personagens. Modelo/provider só aparecem se
vieram da API canônica. A lista e as ações de missão existentes permanecem.

Verificação da primeira sala: teste de projeção com leases ativos, liberados e
missão concluída; teste da página com API `mission_control`, confirmando que
apenas o worker ativo e seu modelo aparecem. Quatro testes de Office e o
typecheck passaram. O mapa é uma primeira visão 2D de estado real, não a
simulação animada do Habblaud. O incremento seguinte acrescentou um endpoint
autenticado que projeta os eventos de ferramenta do ExperienceLedger no mesmo
Office, com limite de 24 e sem argumentos, resultados ou sessões. Testes e
smoke do Electron com hooks reais passaram usando resultado local simulado;
detalhes em `research/NARA_OFFICE_ACTIVITY_2026-11-29.md`. O frontend não lê
`state.db` diretamente e não cria outra autoridade de execução.

Atualização de 30/11: o Office agora abre detalhes do worker e prévias de
artefatos verificados, e o supervisor de delegação publica início, heartbeat e
encerramento dos filhos que realmente executa. Um smoke com `qwen3.5:4b`
confirmou a task e a lease do filho, sem duplicá-las ao repetir o mesmo envelope.
A missão continuou em execução, sem inventar uma verificação de qualidade.
Isso amplia a implementação própria da Nara; não importa o runtime, os papéis,
as imagens ou o código de voz do Manu Lite. Prova e limites em
`NARA_OFFICE_DELEGATED_WORKERS_2026-11-30.md`; o contrato do Office no datasheet
detalha a prévia e os campos ainda indisponíveis.

Referências diretas:

- [README do manu-lite](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/README.md)
- [README do escritório](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/escritorio-ia/README.md)
- [HermesWatcher](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/escritorio-ia/server/sources/hermes-watcher.ts)
- [Licença Habblaud](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/escritorio-ia/LICENSE-habblaud)
