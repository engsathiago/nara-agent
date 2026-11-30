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

## Rechecagem de 30/11 e decisão de aproveitamento

Uma nova consulta ao GitHub e clone de leitura em 30/11 encontrou o **mesmo
commit `673830ce6a46feb8b019e35fe22e863cac2558b1`**. Portanto, esta revisão
complementa a anterior; não representa uma nova versão do projeto externo.
Inspeção estática do código, configuração e licenças: não foram executados o
instalador, o servidor, o build ou testes desse projeto, nem acessada a versão
comercial. Código disponível não equivale a capacidade validada em execução.

| Componente observado | Decisão para a Nara |
| --- | --- |
| Câmera com zoom, arraste, foco no personagem; salas e sprites procedurais em Canvas | Candidato para a apresentação 2D do WP de escritório. Requer adaptação ao plugin nativo e aos eventos canônicos antes de adoção; não está incorporado. |
| Atividades descritas em linguagem comum | Incorporar uma implementação própria na timeline e no registro da tarefa: descrição legível, nome técnico preservado e resultado separado. Sem inferir execução atual por animação ou tempo. |
| Identidade do personagem entre canais | Já há agrupamento por `worker_id` na Nara. Manter identidade persistida; não importar os nomes fixos e o reconhecimento por substring dos títulos. |
| Replay/timelapse e visão diária do Habblaud | Referência de UX. Eventuais reproduções devem usar o histórico canônico, ser identificadas como histórico e nunca reexecutar ferramentas. Não foram transplantadas. |
| Sons WebAudio de teclado, sino e ambiente | São efeitos de interface, não fala. Candidato opcional e desativável; não resolve o gate de voz. |
| Ditado MediaRecorder + Whisper local | Há código herdado, mas não demonstra ganho sobre o ditado existente da Nara. Não importar outro backend de voz. |
| Personas, instalação e leitura direta do banco Hermes | Não incorporar: não acrescentam delegação real, avaliação de aprendizado ou um núcleo necessário à Nara. |

O ditado merece uma distinção adicional. `client/src/ui/dictation.ts` grava
áudio e envia à API; `server/dictation/whisper.ts` transcreve com whisper.cpp.
O `docker-compose.yml` publicado não fornece `HABBLAUD_BIND`; nessa configuração,
`server/config.ts` desliga mensagens e `server/index.ts` não cria o serviço de
ditado. Quando habilitado no Docker, ainda é necessário o auxiliar do host.
Essa conclusão vem do fluxo de configuração, não de um ensaio desse compose.
Não foi encontrado nesse código um ciclo próprio de TTS, wake word ou conversa
full-duplex. A voz em tempo real anunciada pertence a outro produto.

O frontend possui comportamentos decorativos (café, caminhada, jogos) e modo
demo explícito, além de visualização de dados reais. Essas animações não são
evidência de raciocínio, produtividade ou colaboração. O watcher específico
consulta até 40 sessões e lotes de 100 mensagens por sessão; usa nomes fixos
para a personagem principal e títulos para parte dos especialistas. O método
`transcriptPathOf` dessa fonte retorna `undefined`. Recursos genéricos de
replay/terminal do Habblaud não provam suporte completo ao Hermes nessa versão.

Para portar a cena futuramente, o recorte recomendado é **arte/câmera/layout**,
com adapter para `OfficeState` e seleção abrindo o painel nativo já existente.
Não trazer o servidor Node, o watcher SQLite, o mundo social, os instaladores
ou outra fila. Antes de liberar: cobrir ausência de dados, perda de heartbeat,
substituição de worker, troca de perfil, reconnect, movimento reduzido e
fechamento da UI sem interromper execução. A lista acessível deve continuar
representando exatamente o mesmo estado da cena.

Licenças verificadas: MIT na raiz (GuildaHub, 2026) e
`escritorio-ia/LICENSE-habblaud` (Márcio Junior, 2026). Uma futura cópia
substancial de código/arte deve conservar os avisos pertinentes e registrar
o commit de origem. O incremento de descrições usa implementação própria;
não copia código, sprites ou assets externos. O projeto comercial separado
não foi disponibilizado por essas licenças.

Verificação do incremento de descrições: **10 testes de Office passaram em
3 arquivos**; após incluir nomes desconhecidos que coincidem com propriedades
de objeto (`constructor`) e status inválido, os 7 testes da página passaram
novamente. Os casos da timeline e do painel em inglês falharam na base por
ausência das descrições, antes da implementação. Os ensaios renderizam a página
React real com respostas controladas da API: português/inglês, nomes técnicos
preservados, falha e resultado desconhecido sem afirmar sucesso, nenhuma mesa
criada por um evento isolado e evidência do painel restrita à tarefa.
O teste em português registra o idioma como o pacote de idioma do backend;
o incremento não instala esse pacote nem traduz o restante do aplicativo.
Typecheck do renderer e ESLint dos arquivos alterados passaram. Não houve
novo smoke Electron, teste com missão viva ou build do instalador neste
incremento; os ensaios anteriores acima continuam com seus escopos originais.

Referências diretas:

- [README do manu-lite](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/README.md)
- [README do escritório](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/escritorio-ia/README.md)
- [HermesWatcher](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/escritorio-ia/server/sources/hermes-watcher.ts)
- [Licença Habblaud](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/escritorio-ia/LICENSE-habblaud)
- [Licença da raiz](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/LICENSE)
- [Câmera da cena](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/escritorio-ia/client/src/world/camera.ts)
- [Ditado do navegador](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/escritorio-ia/client/src/ui/dictation.ts)
- [Configuração do servidor](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/escritorio-ia/server/config.ts)
- [Compose publicado](https://github.com/thiagomurtasoares/manu-lite/blob/673830ce6a46feb8b019e35fe22e863cac2558b1/escritorio-ia/docker-compose.yml)
