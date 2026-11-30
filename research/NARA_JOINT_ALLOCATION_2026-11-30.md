# Seleção conjunta de especialista, modelo e ferramentas

O incremento corrige uma limitação observada na base `8c14f9155c`: a reputação
escolhia o modelo somente depois que o especialista já havia sido definido.
Uma entrega bem avaliada de outro especialista não podia mudar essa primeira
escolha. Agora o dispatcher compara combinações relevantes e compatíveis,
congela uma única decisão e continua pelo executor nativo existente.

O contrato de uso, os critérios de fallback e os limites estão em
[`NARA_JOINT_SPECIALIST_SELECTION.md`](../docs/NARA_JOINT_SPECIALIST_SELECTION.md).
Este relatório não declara a Fase 5 nem o projeto inteiro concluídos.

## Prova vertical

O harness [`evals/joint_allocation/run.py`](../evals/joint_allocation/run.py)
usou `AIAgent.run_conversation`, hooks e bindings reais, perfis temporários,
catálogo Legião sintético, leitura/escrita de arquivos, terminal local,
`ProcessEvaluator`, Experience Ledger e a API do Office. O servidor HTTP
controlou as respostas tanto da líder quanto dos filhos; não houve chamadas
a LLMs reais nem uso de credenciais pessoais.

Na primeira missão, três chamadas sequenciais criaram três especialistas:

| Tarefa | Especialista / modelo controlado | Ferramentas expostas | Nota |
| --- | --- | --- | --- |
| Ler requisito local | `source_reader` / `joint-reader-16k` | Arquivos | 1 |
| Implementar | `dashboard_builder` / `joint-reasoning-32k` | Terminal e processos | 0 |
| Testar implementação alternativa | `automation_builder` / `joint-engineering-64k` | Arquivos, terminal e processos | 1 |

O primeiro implementador produziu um programa que conta os números em vez de
somá-los. O alternativo produziu a soma correta. O avaliador executou o arquivo
entregue em outro processo e comparou a saída com o critério fixo. Cada tarefa
usou um caminho novo, ausente antes da execução; os hashes dos arquivos
avaliados correspondem às escritas observadas nos workers. O marcador privado
do oráculo não apareceu nas requisições aos modelos. Isso não demonstra
isolamento do sistema de arquivos do worker convencional.

Na missão seguinte, com outro conjunto de números, a base voltou a escolher
`dashboard_builder`/`joint-reasoning-32k` e obteve nota 0. A implementação
escolheu `automation_builder`/`joint-engineering-64k` e obteve nota 1. O binding
registra `verified_joint_outcomes`, o hash da configuração, os perfis e a
referência ao artefato da avaliação anterior. As instruções completas do
especialista escolhido estavam no pedido real enviado ao filho; as dos demais
não foram anexadas. O especialista de arquivos foi descartado das três rotas
por não fornecer o terminal exigido.

O ensaio verde fez **18 requisições HTTP controladas e quatro avaliações reais**.
O pedido com uma ferramenta ausente não criou worker nem iniciou avaliação.
Reapresentar a observação terminal não gerou HTTP, outra avaliação ou evento
duplicado. Isso é replay da observação, não garantia de idempotência da execução
convencional. O Office mostrou três tarefas na primeira missão e uma na segunda,
com leases liberados; ambas as missões permaneceram `running`, sem inventar a
verificação global necessária para concluí-las.

## Base e diferenças de protocolo

A base não anuncia `required_tools`; o adapter do harness omitiu esse campo em
cinco chamadas e registrou a ausência. Na versão nova, o campo foi anunciado e
enviado. Portanto, não se trata de um benchmark de protocolos idênticos ou de
ganho de qualidade de LLM. A comparação demonstra a limitação antiga, a decisão
nova e o funcionamento das restrições. O harness verde também adiciona
asserções de proveniência; os recibos originais da base foram preservados.

Uma tentativa preliminar da base usou perfis de rota disjuntos e expôs outro
limite antigo: a interseção vazia de uma rota abortava o pool antes de comparar
as restantes. Esse ensaio de desenvolvimento não é a base final. A prova final
usou um teto comum nas rotas e perfis distintos por especialista. O seletor
novo descarta combinações incompatíveis individualmente; configuração com
estrutura inválida continua sendo erro.

## Revisão e validação

- **216 testes direcionados passaram**, em 15 arquivos, na integração dos
  componentes. Não é uma execução da suite inteira do repositório.
- **16 checks passaram**, com zero bloqueios e zero alertas de health.
- A revisão independente encontrou que o executor scoped expõe somente
  `terminal`, enquanto o toolset convencional também oferece `process_manage`.
  A correção restringe o pool scoped à superfície real; o teste falhou antes da
  correção e passou depois. Isso não substitui um novo ensaio Docker completo.
- Os testes cobrem fallback, abstenção, falta de ferramentas, perfis inválidos,
  mudança de ambiente/prompt, corrupção de evidência, replay, superfície real
  do filho, Tool Search e callbacks antigos com assinatura restrita.

Os resultados completos, o manifesto e os logs de integração estão em
[`evidence/joint-allocation-2026-11-30/`](evidence/joint-allocation-2026-11-30/).
`base.json.gz` e `green.json.gz` preservam os bytes dos JSONs originais após
descompressão; o manifesto contém hashes dos arquivos comprimidos e originais.
A árvore de produção integrada foi comparada à árvore exercitada pelo ensaio
verde, e o hash do harness confere. A varredura dos recibos não encontrou os
padrões de credenciais procurados; todos os dados de tarefa são sintéticos.

Para executar novamente em um ambiente de desenvolvimento já provisionado,
escolha um diretório de saída que ainda não exista:

```sh
python -m evals.joint_allocation.run --output "${TMPDIR:?}/nara-joint-allocation-novo"
```

O harness isola seu perfil nesse diretório, inicia seu servidor HTTP local e
retorna saída diferente de zero se o circuito não cumprir as asserções.

## O que permanece aberto

A pesquisa deste ensaio leu uma fonte sintética local. A exploração da segunda
implementação foi solicitada explicitamente pela redação da tarefa e pelo
requisito de contexto; não foi descoberta autonomamente. Os modelos são
identidades controladas, não três LLMs reais. Custos desconhecidos permaneceram
desconhecidos. Não se demonstrou superioridade geral, confiança estatística,
ganho transferido, pesquisa web autônoma nem o fechamento de todos os campos de
Agent Profile. Os requisitos originais da seção 18 do build contract continuam
com esses gates abertos. O instalador pessoal não foi reconstruído neste
incremento; a VPS continua sendo uma etapa posterior.
