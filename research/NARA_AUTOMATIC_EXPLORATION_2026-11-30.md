# Exploração automática controlada de workers

A base `a67eb06f7f` selecionava combinações com histórico, mas não experimentava
automaticamente uma alternativa desconhecida. O incremento mantém o worker
original e acrescenta um desafiante compatível quando a categoria tem avaliador,
ambiente reproduzível e crédito disponível na missão. Usa a delegação, os leases,
o journal e o avaliador existentes.

O contrato e a configuração estão em
[`NARA_CONTROLLED_WORKER_EXPLORATION.md`](../docs/NARA_CONTROLLED_WORKER_EXPLORATION.md).
Esta entrega não conclui o projeto nem o requisito geral de exploração em todos
os ambientes.

## Prova vertical e base

O harness [`evals/automatic_exploration`](../evals/automatic_exploration/) usa
`AIAgent.run_conversation`, hooks, bindings, Mission Store, MemoryBroker, terminal
Docker sem mounts do host, ProcessEvaluator e API do Office reais. A líder e os
dois modelos filhos são controlados por um servidor HTTP local. Não houve
inferência de LLM real, uso de credenciais pessoais ou VPS.

As primeiras quatro solicitações são idênticas. Não pedem outro modelo ou
especialista, nem alteram `min_context` para forçar a escolha. Um catálogo Legião
sintético contém um especialista; as duas rotas têm ferramentas e orçamento
iguais. Os três primeiros workers efetivamente admitidos geram os créditos.
Na quarta chamada, o original A permanece e B é acrescentado automaticamente.

Ambos leem o mesmo snapshot de números por terminais em contêineres distintos.
O HTTP controlado faz A entregar `0` e B entregar a soma lida. O avaliador em
outro processo compara a resposta com um oracle privado congelado. O par recebe
notas 0 e 1. A missão seguinte tem outros números e seleciona B, com referências
à evidência anterior; sua resposta `45` passa no mesmo critério.

O mesmo harness, byte a byte, executou sobre a base: A/A/A/A e novamente A na
missão seguinte, cinco avaliações e nenhuma comparação. Campos novos aparecem
como ausentes. O relatório da base falha os critérios da funcionalidade nova,
como esperado; não representa uma execução verde dessa funcionalidade.

| Cenário final | Resultado observado | HTTP total / chat dos filhos | Avaliações / comparações |
| --- | --- | --- | --- |
| Sucesso | A/A/A/(A+B), depois B; notas do par 0/1 | 35 / 12 | 6 / 1 |
| Falha do desafiante | Erro HTTP 400 após leitura real; original concluído, depois A | 35 / 12 | 5 / 0 |
| Modelo indisponível | Desafiante `skipped`, zero inferência e nenhuma lease; original concluído | 32 / 10 | 5 / 0 |
| Perfil incompatível | Alternativa sem terminal excluída antes da escolha; depois A | 31 / 10 | 5 / 0 |

HTTP total inclui descoberta de metadados e chamadas da líder. Nenhuma dessas
requisições é inferência de um LLM real. Nos pares incompletos, a nota isolada do
controle continua inspecionável, mas o par inteiro fica fora da reputação. Os
quatro cenários finais passaram todos os seus checks, sem contêineres próprios
restantes. O Office mostrou somente tarefas e leases realmente criados; as
missões permaneceram `running`, sem inventar verificação global de conclusão.

## Retomada, quota e revisão

Repetir a chamada no mesmo pai e após fechar/recriar `AIAgent`, restaurando o
prefixo pelo caminho nativo e pelo SessionDB, retornou recibos sem novos HTTP,
avaliações, créditos ou eventos. A restauração ocorreu no mesmo processo Python;
não é uma prova de reinício completo do daemon ou da máquina. Os contadores de
replay começam depois da construção/restauração do agente.

O ensaio descobriu que a chamada direta `_invoke_tool` não encaminhava o
inventário/contexto do host aos hooks, embora o executor de turnos o fizesse.
O contexto restaurado era igual; o hook recebia contexto desconhecido e
rejeitava o binding. A correção encaminha e vincula o snapshot nesse caminho,
preservando a revalidação antes de criar filhos e o contexto externo de chamadas
já verificadas. As tentativas anteriores e seus resultados negativos foram
preservados; não contam como gates finais verdes.

Os testes também verificaram reserva transacional sob concorrência, decisões
negadas duráveis, reconstrução do estado, ausência de reembolso para tentativas
incertas e a janela entre reserva confirmada e rollback do binding. Uma entrada
alterada não reutiliza a identidade anterior. Revisões corrigiram leitura de
memória revogada/alterada, prioridade do original quando falta orçamento ou o
modelo extra está indisponível, e tratamento de tarefas curtas em pares.

**Validação local:** 318 testes distintos passaram em duas rodadas de integração:
251 em 17 arquivos antes da correção inline e 67 em quatro arquivos depois dela.
Houve 12 skips por plataforma na segunda rodada. Os logs e commits de cada
rodada estão no manifesto. Uma fixture antiga de saída estruturada, que já
falhava na base por atributos ausentes, foi corrigida sem mudar suas asserções.
Essas rodadas não são a suite inteira do repositório. Limite de sessão e par
sequencial com concorrência 1 foram cobertos por testes do host, não pelo
harness vertical acima.
Os **16 checks do repositório passaram** na árvore integrada, sem bloqueios
ou alertas de health. A revisão independente não encontrou bloqueador restante
no controle de quota e no executor do par.

## Evidência e limites

[`evidence/automatic-exploration-2026-11-30/`](evidence/automatic-exploration-2026-11-30/)
contém nove recibos comprimidos, incluindo desenvolvimento, base e quatro gates
finais, mais manifesto e logs. A descompressão preserva os bytes originais; os
hashes foram conferidos. O código de produção e o harness integrados foram
comparados com a árvore efetivamente exercitada. A varredura dos três padrões
de tokens registrados no manifesto não encontrou correspondências; não é uma
auditoria universal de segredos.

O recorte atual exige categoria configurada, avaliador e terminal isolado com
imagem por digest. Não duplica tarefas convencionais com efeitos externos.
A identidade do modelo vem do provider, não de atestação dos pesos. O orçamento
registra limites de execução; custo monetário desconhecido continua desconhecido.

A mudança de A para B demonstra aprendizado do roteamento a partir de resultados
controlados. Não demonstra aumento de competência de LLM, ganho estatístico,
autoaperfeiçoamento geral ou três especialistas com LLMs reais. Classificação
automática de tarefas, inventário amplo, Agent Profile completo e as demais
exigências do datasheet permanecem abertas. O instalador não foi reconstruído
neste incremento; a VPS continua posterior.
