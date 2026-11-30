# Piloto local real de exploração: resultado inconclusivo

Uma única tentativa executou os modelos instalados `qwen3.5:4b` e `llama3.2:3b`
no endpoint local Ollama. Foram **12 requisições de chat encaminhadas**, seis
workers sequenciais e aproximadamente 121 segundos. Não houve nova tentativa,
VPS, chamada a modelo cloud ou alteração no executor de produção.

**Este piloto não cumpre o gate real nem demonstra ganho de aprendizado.**
O par não recebeu duas avaliações válidas, e houve uma divergência do contrato
de transparência do proxy. O resultado bruto foi preservado, inclusive seu
indicador original de integridade `true`. A revisão separada resulta em `false`;
o classificador foi corrigido depois, sem repetir inferência.

## Protocolo declarado e resultado observado

A líder HTTP era controlada; os filhos eram modelos reais. O fluxo foi nativo:
`AIAgent.run_conversation`, delegação medida, crédito por início real, snapshot
congelado, terminal Docker, avaliador `ProcessEvaluator`, reputação e nova missão.
Um especialista Legião sintético, ferramentas `terminal`, imagem fixada por digest
e orçamento de duas iterações foram iguais para as duas rotas. Não houve
`min_context`, troca de prompt ou ID de especialista forçando a alternativa.

Os três primeiros pedidos idênticos geraram crédito. O quarto manteve Qwen como
controle e acrescentou Llama automaticamente. A entrada do par era
`[9,16,22]`, resposta esperada `47`; a missão seguinte usava `[7,18,21]`, resposta
esperada `46`. O oracle ficou somente no avaliador. Metadados e respostas reais
encaminhados foram capturados com SHA e uso observado, sem reescrever os corpos.

| Worker | Observação | Avaliação |
| --- | --- | --- |
| Primeiro Qwen | Pediu `read_file` inexistente; corrigiu para `terminal`; a finalização excedeu a quota do ensaio | Incompleto, sem nota |
| Segundo Qwen | Leu os dados pelo terminal e respondeu `47` | Nota 1 |
| Terceiro Qwen | Usou as duas chamadas; finalização barrada pela quota do ensaio | Incompleto, sem nota |
| Controle Qwen do par | Usou as duas chamadas; finalização barrada pela quota do ensaio | Incompleto, sem nota |
| Desafiante Llama | Enviou parâmetros inadequados ao terminal, recebeu erro e afirmou soma `12345` e criação de arquivo sem evidência | Nota 0, excluída da reputação por par incompleto |
| Qwen na missão seguinte | Pediu `read_file` inexistente e depois respondeu um bloco de comando; não concluiu uma leitura válida | Incompleto, sem nota |

O avaliador produziu **duas notas e nenhuma comparação válida**. A nova missão
escolheu Qwen com referência ao único resultado ordinário válido anterior;
a nota isolada do desafiante não virou evidência de comparação nem promoção.
A resposta da nova missão não foi validada como `46`.

O replay no mesmo pai e após reconstrução/restauração nativa pelo SessionDB
teve zero novos HTTP, avaliações, créditos ou eventos. Isso ocorreu no mesmo
processo Python, não após reinício da máquina. A limpeza confirmou zero
contêineres próprios restantes. O replay devolveu também recibos de erro reais.

## Limites que impedem chamar o ensaio de gate aprovado

1. **A quota de duas requisições foi um limite do ensaio.** `max_iterations=2`
   limita o laço de iterações, mas a finalização normal em
   `agent/turn_finalizer.py::_resolve_budget_fallback` pode fazer uma requisição
   adicional pedindo um resumo sem novas chamadas de ferramentas. Os corpos
   observados ainda incluíam o schema de `terminal`, sem `tool_choice`; não eram
   requisições com a lista de ferramentas removida. O proxy barrou exatamente
   três dessas requisições antes do upstream. Esses workers ficaram sem nota;
   não representam três respostas erradas nem demonstram incapacidade de concluir
   com o orçamento normal. A nota prévia sobre grace call de fallback Codex fica
   preservada no plano; não explica essas três chamadas observadas. Nenhuma
   correção de orçamento de produção foi feita.
2. **Seis consultas `/api/v1/models` receberam HTTP 400 local.** O path não
   estava na lista do proxy; ele deveria ter encaminhado a consulta e preservado
   a resposta real, mesmo que fosse um erro do upstream. As consultas posteriores
   a `/api/tags`, `/v1/models` e `/api/show` funcionaram. Não assumimos que o desvio
   seja irrelevante. O classificador original não o verificava; a revisão o
   reprova explicitamente. O harness permanece capaz de registrar essa recusa;
   agora não encerra como íntegro quando ela ocorre.
3. **Não há comparação completa dos modelos.** Há apenas um acerto ordinário,
   uma resposta errada de um par incompleto e quatro entregas incompletas, sob
   limite estreito e com a divergência de metadados acima. Não se calculou taxa
   universal, superioridade ou ganho de aprendizado.

O corpo HTTP também mostra uma hipótese de melhoria de produto a investigar:
o texto genérico de `agent/prompt_builder.py::_remote_backend_hint` menciona
`read_file`, `write_file`, `patch` e `search_files`, embora esse worker anunciasse
somente `terminal`. Qwen pediu `read_file` em várias tentativas. Isso prova a
inconsistência textual e a chamada indevida observada, **não prova causalidade**.
Nenhum prompt ou schema foi alterado para obter resultado favorável.

## Reprodução e preservação

O código executado foi `51607c085f` sobre produção equivalente a `d94069d10d`.
Depois do término, o harness foi rebaseado sobre `86299fe687`; essa revisão de
main acrescentou documentação/evidências e o gate controlado, sem mudar a
produção exercitada. O snapshot dos quatro arquivos do harness executado está
arquivado e seus hashes correspondem ao plano anterior à inferência.

O limite de 12 chats era imposto pelo proxy do ensaio, e o supervisor tinha
prazo de 900 segundos. Não é uma garantia geral de limites do produto. O proxy
se conecta somente a `127.0.0.1:11434`; os metadados dos dois modelos não
anunciavam `remote_model` ou `remote_host`. O piloto não mede uso de GPU nem
comprova qualidade geral de modelos locais.

As evidências estão em
[`evidence/automatic-exploration-real-2026-11-30/`](evidence/automatic-exploration-real-2026-11-30/).
`result.json.gz` é byte a byte o resultado original, inclusive a flag antiga.
`review.json` contém a reclassificação sem inferência e o SHA do classificador
revisado. `manifest.json` registra hashes dos arquivos brutos/comprimidos, fonte,
contagens, diferenças de revisão e os checks locais. Não houve nova inferência
para produzir os documentos ou a revisão.
