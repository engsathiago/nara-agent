# Especialista, rota e contexto restrito na delegação real

Base examinada: `9a0418daa288e68f30a7a041ba7bce8d39a8fb0e`.
O executor scoped anterior dependia de uma sessão e de objetivos exatos em
`config.yaml`. O hook de especialistas acrescentava `context`, que esse caminho
recusava. A seleção de template/modelo e a entrega de memória restrita eram
caminhos distintos, apesar de existirem no mesmo repositório.

## Implementação

O provider existente `nara-measured` oferece `execution: scoped_terminal` e
`memory_ids` quando o operador configura `scoped_terminal`. O mesmo hook que
resolve Legião/skills prepara um binding persistido: instruções, contexto
explícito, IDs, modelo local efetivamente escolhido e teto de iterações. Sem
especialista correspondente, conserva a tarefa como worker genérico. Não
cria outra líder, banco de missão ou catálogo pessoal no código público.

O core consome um pacote genérico `scoped_execution` da rota confiável. Não
importa o plugin e não lê os parâmetros particulares dele. Reusa MemoryBroker,
WorkerJournal, o cliente AIAgent em processo temporário e o terminal Docker.
Cada tarefa tem grant, worker ID e contêiner próprios; a concorrência respeita
o teto existente. Threads preservam o contexto do perfil. Os comandos ficam
no Docker sem rede nem montagem do host; cliente LLM e supervisor rodam no
host. Isso não equivale a virtualizar o processo Python inteiro.

O contexto explícito pode incluir o especialista selecionado. A memória é um
snapshot de registros concedidos, não uma herança automática da conversa,
SOUL, arquivos ou memória inteira do pai. IDs, validade e hashes são conferidos
novamente antes de reentregar um resumo armazenado. A admissão sem recibo
permanece indeterminada e não gera uma segunda inferência.

O modelo, endpoint, limites, instruções e pacote de execução participam da
identidade do journal. O binding impede reranquear uma chamada já preparada;
mudança na configuração do perfil exige outra chamada. A configuração não
depende do texto exato da tarefa nem de um ID de sessão cadastrado manualmente.

## Prova vertical e falha encontrada

`evals/scoped_memory_workers/routed.py` executa a líder por
`AIAgent.run_conversation`. Um servidor HTTP controlado fornece a decisão de
delegar e as respostas de dois modelos diferentes. O restante é real: plugins,
resolução de especialistas, banco de memória, grant, subprocessos, terminais
Docker, journal e API autenticada do Office. Os dados são sintéticos.

1. Na base, a chamada recusou `execution`/`memory_ids`; nenhum filho executou.
2. A primeira integração falhou: o executor sequencial perdeu `tool_call_id`
   ao encaminhar a chamada. O journal recusou a primeira execução; a chamada
   direta pelo helper, que preservava o ID, funcionou. Esse resultado não foi
   contado como prova integrada aprovada.
3. A correção encaminha o ID na closure sequencial. Um teste com o loop real
   confirmou que dois envelopes distintos chegam intactos ao dispatch.
4. A prova completa foi repetida após essa mudança e passou.

Resultado controlado final: seis requisições de inferência (duas da líder e
duas de cada filho), dois templates Legião distintos, duas rotas de modelo,
dois registros concedidos e dois contêineres distintos. Uma barreira na primeira
requisição de cada filho confirmou que ambos chegaram à inferência ao mesmo
tempo. Cada comando leu somente seu snapshot; sentinelas do host, conversa do
pai e registro irmão não chegaram ao outro worker.

Depois de fechar e recriar a líder no mesmo perfil, o replay não fez nova
requisição. Alterar o catálogo não substituiu o contexto congelado. Revogar
um registro recusou a reentrega daquele resumo. O Office tinha duas tarefas e
dois leases liberados; a missão permaneceu `running`, sem verificação de
qualidade fabricada. Nenhum contêiner pertencente à prova restou.

Recibos em `research/evidence/routed-scoped-2026-11-30/`: `baseline.json`,
`missing-envelope.json` e `controlled.json`. Os dois primeiros são o objeto
JSON emitido pelo harness, sem o prefixo de progresso do terminal; nenhuma
medida foi alterada. O harness passou a separar progresso em stderr de seu
resultado JSON. O resultado controlado não mede a qualidade de um LLM real
nem ganho de uma equipe sobre um executor individual.

## Uma tentativa de desenvolvimento com Qwen real

O harness `routed_live.py` declarou o caso antes da execução e consumiu o plano
uma única vez. A líder foi controlada; o filho usou `qwen3.5:4b` local real,
com metadados obtidos do daemon. Recebeu um registro sintético cujo `content`
era JSON com valores 17, 23 e 11. A instrução exigia ler o snapshot pelo
terminal e devolver somente o inteiro total.

O modelo fez duas inferências e uma chamada de terminal. O comando leu e
calculou corretamente `51`, exit 0; a resposta final foi `**51**`. O HTTP bruto
confirma que o Markdown veio do modelo. Como o oracle declarado exigia `51`,
**`answer_verified=false` e `fixture_passed=false` foram preservados**. Não
houve nova tentativa, normalização oportunista nem promoção de habilidade.
Os tempos observados de inferência foram aproximadamente 18,67 s e 0,74 s;
um caso não constitui benchmark de desempenho.

O replay não fez nova inferência, o Office registrou tarefa encerrada e lease
liberada, a missão permaneceu `running` sem verificação, e nenhum contêiner
próprio restou. As sentinelas do pai/host não apareceram no prompt do filho.
Isso comprova o caminho executado nessa tarefa, não planejamento autônomo,
aprendizado, isolamento geral ou qualidade confiável do modelo.

A subpasta `live-development/` arquiva plano, início, resultado e manifesto
de manutenção. `chat-wire.jsonl` contém somente as duas linhas de inferência
do registro HTTP original, sem alterar seus corpos; consultas de inventário
local foram omitidas. Nenhum cabeçalho de autenticação é registrado.
Após a execução, o harness ganhou apenas timeout de 15 s nos subprocessos de
metadados Git e traceback no tratamento de falha. O manifesto conserva os
hashes executado/final e dos artefatos originais; o modelo não foi repetido.

## Revisão de lotes mistos

A revisão final identificou outra reprodução sem inferência: um lote misto
congelado antes de uma alteração de configuração podia perder o marcador
scoped quando o provider recusava sua rota. Nesse caso, a parte convencional
continuava elegível para execução. A correção recusa o lote misto no hook,
antes de preparar ou recuperar o binding. O mesmo caminho precisa cobrir
`action: spawn`; ações de controle permanecem fora da preparação.
Quatro casos falharam na base e passaram com a correção (nova chamada e
replay, com spawn implícito e explícito). A rodada dessa correção passou
40 testes, incluindo regressões; não houve nova inferência de modelo.

## Validação automatizada

A combinação final passou **36 testes em quatro arquivos** pelo runner
canônico: contratos de scoped workers, seleção de especialistas, integração
do dispatch e preservação do identificador do envelope no loop real. Os
resultados controlados e o ensaio de desenvolvimento acima são provas
separadas; não se convertem em um gate geral de autonomia ou aprendizado.
As 16 verificações de `scripts/check --base 9a0418daa288` passaram, sem
achados bloqueantes ou consultivos de code health nos 17 arquivos Python.

## Limites que permanecem

- Somente Ollama local, com endpoint IPv4 loopback e metadados de modelo
  instalado; não atesta honestidade de daemon comprometido.
- Somente terminal, resultado em texto e arquivos temporários. Sem workspace
  persistente compartilhado, ferramentas browser/file/MCP ou artifact handoff.
- Entrega joined em one-shot/inline. Background interativo, lotes mistos,
  imagens, schemas, grupos e subdelegação são recusados antes do spawn.
- `max_worker_cost_usd` continua recusando esse executor. Custo desconhecido
  não vira zero; o contrato de teto por requisição do worker convencional não
  é transferido para ele.
- O termo `completed` significa término da execução. Não fecha a missão,
  não aprova resposta e não produz reputação de qualidade automaticamente.
- Retomada de admissão sem recibo, isolamento geral e ganho medido de equipe
  continuam requisitos em aberto. A VPS não participou desta etapa.
