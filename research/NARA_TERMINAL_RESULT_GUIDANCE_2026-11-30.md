# Orientações do terminal por chamada

As respostas de saída longa e processos em segundo plano recomendavam ferramentas
ausentes em workers com acesso reduzido. O contexto `enabled_tools` já enviado
pelo agente agora chega ao handler e aos renderizadores do terminal. A lista vem
do host, não dos argumentos do modelo nem do catálogo global de outra sessão.

O caminho cobre truncamento, lançamento em segundo plano, promoção por timeout,
yield, handoff e erros de parâmetros/PTY. As recomendações usam `process_manage`
quando disponível. Um erro anterior ao lançamento pede o ID que será retornado,
sem fingir que já existe um processo. Ferramentas deferred não são presumidas
pela simples presença de `tool_call`.

O arquivo completo de stdout fica no host da Nara. Uma execução em Docker/SSH
não demonstra que esse arquivo possa ser lido dentro do backend. O caminho
interno `_host_local` também não altera o backend das próximas ferramentas.
Nesses casos a mensagem identifica a referência sem prometer acesso. Nenhum
arquivo foi montado ou copiado para o worker por esta correção; acesso ao conteúdo
omitido em um workspace remoto continua sendo uma capacidade distinta.

## Evidência

- Oito falhas comportamentais foram reproduzidas na base anterior à correção.
- Na revisão integrada: **99 testes passaram**, zero falhas e cinco casos
  específicos de Linux foram ignorados no macOS, em onze arquivos.
- As **16 verificações locais** passaram, sem alertas de complexidade.
- Um smoke manual usou `handle_function_call` e processos reais no Mac, com
  `HOME` e `NARA_HOME` temporários, sem LLM, gateway ou notificações pessoais.
  Três chamadas alternaram ferramentas reduzidas/completas/reduzidas. Cada uma
  preservou o stdout completo de 11.455 caracteres, incluindo cabeça, meio e fim;
  a resposta visível tinha 844 caracteres. As notas seguiram a chamada atual.
- Três processos em segundo plano terminaram com código zero. O controlador do
  ensaio consultou os IDs usando `process_manage` com sua própria superfície
  autorizada; isso não concede essa ferramenta ao worker reduzido. Ao final,
  nenhum processo próprio permanecia ativo.

Os arquivos originais e hashes estão em
[evidence/terminal-result-guidance-2026-11-30](evidence/terminal-result-guidance-2026-11-30/).
O manifesto distingue a revisão exercitada pelo smoke da revisão equivalente
usada na integração. O ensaio não mede melhora de modelos, não valida acesso a
arquivos de spill remotos e não encerra os gates de autonomia ou equipe.

## Operação e retorno

Não há configuração nova: chamadas do agente já fornecem sua lista de ferramentas.
Chamadores diretos que não a fornecem recebem orientação conservadora, sem
inferir capacidades de outra sessão. Execução, ownership, notificações e limpeza
permanecem no caminho existente. O retorno consiste em reverter a mudança de
orientação, sem migração de banco ou alteração de artefatos do usuário.
Esta etapa atualiza o código e a documentação; não reconstrói o instalador pessoal.
