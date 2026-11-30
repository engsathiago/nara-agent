# De uma entrega comum à próxima escolha de worker

Base de trabalho: `a9d58517bd6a6c48d89ef9d753501d4fefd62488`.

## Lacuna confirmada

O `ModelPerformance` existente lê missões de benchmark concluídas e seus
recibos verificados. Ele não avalia entregas das tarefas normais. O hook comum
`subagent_execution` acompanha início, heartbeat e término de workers
convencionais e scoped, mas na base não entrega o resultado nem a configuração
efetiva a um avaliador. O binding do especialista comprova preparação, não
execução nem acerto.

O requisito correspondente é o ciclo descrito na seção 18 do contrato de
construção: entregar, verificar, atualizar reputação e melhorar a alocação da
missão seguinte. O simples encerramento da lease não satisfaz esse requisito.

## Contrato do incremento

O core transporta um contexto opaco do provider e observa a execução. A
semântica de categoria, especialista e avaliação permanece no plugin. O
avaliador é código Python do operador, fixado por hash e arquivado antes do
worker. Seus dados privados não são encaminhados no prompt do filho.

As evidências da tarefa normal são separadas das comparações de benchmark.
O critério de avaliação, o especialista e a configuração delimitam o uso das
observações. Essa escolha baseada no histórico não muda os pesos do modelo,
não demonstra generalização e não torna equivalentes tarefas de dificuldade
diferente.

O teste vertical deve usar a líder real e o caminho de delegação real. Apenas
as respostas HTTP dos modelos são controladas. O avaliador executa em processo
real e cria evidência em arquivo. A decisão da missão seguinte precisa vir do
roteador de produção, sem injetar uma preferência ou chamar manualmente o
serviço de avaliação para fabricar a passagem do circuito.

Reapresentação da observação deve ser idempotente para a avaliação. Isso não
acrescenta replay durável à execução convencional. Evidência adulterada,
entrega truncada ou redigida e informação insuficiente não recebem aprovação.

## Resultados

A implementação foi exercitada pelo harness
`evals/worker_reputation/run.py`. A base e o primeiro resultado aprovado usaram
os mesmos casos e o mesmo servidor HTTP, inclusive o campo `model` nas
respostas. As execuções iniciais que ajustaram configuração/servidor do harness
foram preservadas localmente como desenvolvimento, sem contar como provas.

Na base, três tarefas executaram comandos de terminal reais e retornaram os
valores calculados 17, 25 e 23 nas ferramentas. O modelo controlado A devolveu
uma resposta errada, B devolveu a resposta correta e a terceira tarefa voltou
a A: rotas **A/B/A**, sem avaliações independentes. A segunda tarefa exige
mais contexto para exercitar B; isso é uma escolha explícita do ensaio, não
uma demonstração de exploração automática.

Na implementação inicial, as rotas foram **A/B/B**, com notas 0/1/1. O runtime
observou cada entrega e acionou o avaliador pelo hook de produção, sem chamada
manual para fabricar a nota. A nova sessão escolheu B usando a evidência das
sessões anteriores. A missão permaneceu sob seu contrato de conclusão; uma
nota do worker não virou aprovação automática da missão.

## Correção de equivalência antes da seleção

A revisão identificou que configuração em disco, rubrica e especialista não
bastavam: dois pais com ferramentas ou contexto herdado diferentes podiam
receber a mesma vantagem de roteamento antes de aparecer outra variante no
histórico. O core agora fornece um envelope de ambiente, somente com hashes,
antes de preparar a delegação. Esse envelope é congelado e participa da
identidade usada pelo plugin. O runtime confirma o vínculo ao observar a
execução. Estado ausente fica desconhecido, sem vantagem no roteamento.

Uma prova real de hook falhou antes dessa correção e passou depois. Nova
sessão equivalente mantém a partição; mudanças de ferramentas ou contexto
inicial alteram a partição antes da seleção. Chamadas sem avaliador configurado
preservam a identidade de bindings legados.

O ensaio vertical final acrescentou a sessão com contexto inicial diferente:
rotas **A/B/B/A/A**. As três primeiras usam histórico compatível; a quarta,
com prefill diferente, retorna à escolha por capacidades; a quinta altera o
prompt do especialista e também não reutiliza o histórico anterior.

Nesse ensaio houve cinco execuções reais do `ProcessEvaluator`, cinco tarefas
com terminais reais e vinte requisições HTTP de modelos controlados. Repetir
somente a observação de conclusão não gerou HTTP, nova avaliação ou alteração
dos eventos. Corromper os dois resultados de B retirou suas estatísticas;
restaurar os bytes restaurou exatamente a projeção. Mudar a configuração
excluiu o histórico anterior. O marcador privado do oráculo não apareceu nos
requests dos filhos; esse teste mede encaminhamento HTTP, não isolamento do
sistema de arquivos dos workers convencionais.

## Verificação e recibos

A rodada combinada final passou **52 testes em quatro arquivos**: avaliação
de workers, ambiente do host, observação de execução e despacho scoped de
especialistas. Houve também regressões focadas do core e do plugin nas etapas
de implementação; seus totais não devem ser somados como testes distintos.
As provas verticais acima são adicionais e usam respostas HTTP controladas.
O conjunto final passou as 16 verificações de `scripts/check`, sem achados
bloqueantes ou consultivos de code health nos 30 arquivos Python alterados.

A primeira rodada de CI encontrou três falhas no dublê compartilhado de
construção de workers usado pelos testes antigos de roteamento. Ele não
fornecia `max_iterations` e `tools`, campos inicializados no `AIAgent` real.
A correção mantém as asserções e completa o dublê; não modifica o runtime nem
remove a validação de observações desconhecidas.

Os arquivos em `research/evidence/worker-reputation-2026-11-30/` preservam os
JSON originais de base, primeiro resultado aprovado e resultado final, além
do manifesto com hashes, commits e distinção entre execução e avaliação.
Nenhuma resposta real de LLM foi produzida nesses ensaios e não foi medido
um ganho geral de aprendizado.

## Limites restantes

- Requer categoria e avaliador confiado configurados, missão vinculada e
  evidência suficiente da rota. Não classifica toda tarefa nem inventa oráculos.
- Seleciona o modelo dentro do especialista já escolhido; não fecha a busca
  conjunta de especialistas/modelos/ferramentas nem a prova de três modelos
  com ferramentas diferentes exigida pelo contrato completo.
- `success_rate` se refere apenas às entregas avaliadas. Falhas de execução,
  avaliações indeterminadas e casos sem prova ficam nos registros; não viram
  notas inventadas nem uma taxa global de sucesso.
- A observação cobre tentativas principais do runtime. Identidade de modelo
  informada pelo servidor não atesta pesos; retries internos do SDK e chamadas
  auxiliares não são contabilizados como prova completa. MoA fica desconhecido.
- O avaliador é um processo separado com ambiente reduzido, não sandbox geral.
  Resumo redigido/truncado ou rota não confirmada não recebe nota por este caminho.
- A idempotência da avaliação não acrescenta replay da execução convencional.
- Não houve mudança do perfil pessoal, publicação de credenciais, uso de VPS,
  rebuild de instalador ou promoção de habilidades neste incremento.
