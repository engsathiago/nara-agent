# Workers com memória concedida e terminal isolado

O modo optativo `ollama-local-terminal` de `delegation.scoped_memory_workers`
usa o loop de produção `AIAgent`. O supervisor mantém o banco de memória,
valida os IDs concedidos e entrega um snapshot de até 32 registros ativos
(até 16.000 caracteres por registro) a um contêiner descartável. O modelo tem
somente `terminal`; pode calcular e executar código dentro desse contêiner.
Resultados devem voltar como texto: arquivos criados no contêiner são
temporários e esta opção não entrega um workspace persistente.

Exemplo de configuração no perfil proprietário:

```yaml
delegation:
  max_iterations: 4
  scoped_memory_workers:
    session_id: sessao-da-lider
    backend: ollama-local-terminal
    model: qwen3.5:4b
    terminal:
      image: python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
      docker_host: unix:///caminho/absoluto/docker.sock
    workers:
      Leia os registros concedidos e responda com seus conteúdos.:
        toolsets: [terminal]
        memory_ids: [id-do-registro]
```

O operador fornece a sessão autorizada, o objetivo exato, os IDs e o socket
local. Depois, a líder chama o `delegate_task` existente com esse objetivo.
O Docker e a imagem fixada devem estar disponíveis no host Unix; não há
fallback para o terminal do Mac nem instalação automática nesta opção. A
rota de inferência é o Ollama local em `127.0.0.1:11434`, conferido por seus
metadados locais antes de admitir trabalho novo. O daemon local é confiável;
a verificação não atesta pesos ou um daemon comprometido.

Cada filho recebe um processo e perfil novos, sem prefill, SOUL, memória,
credenciais ou configuração de plugins do pai. A ferramenta executa no Docker
sem rede, sem montagem do perfil/host e sem proxy de credenciais. A imagem é
fixada por digest e a configuração efetiva é inspecionada antes da inferência.
O supervisor copia apenas o snapshot para `/opt/nara-worker/context.json`.
O código do modelo não é executado no host. O host continua responsável pelo
cliente LLM, broker, journal e gerenciamento do Docker.

O journal compartilhado guarda admissões e recibos por sessão e envelope de
chamada. Modelo, objetivos, IDs, limite de turnos, backend, imagem e endpoint
participam da identidade; a mudança de uma operação já admitida é recusada.
Um replay terminal não faz nova inferência. Antes de entregar um resumo
armazenado, o broker confere novamente autorização e hashes dos registros.
Uma admissão sem recibo permanece `indeterminate`; não é reexecutada.

O grant expira em 120 segundos; o AIAgent tem orçamento de execução de 100
segundos e respeita o teto de turnos existente (no máximo oito neste modo).
Cancelamento e expiração encerram o grupo de processos e removem somente os
contêineres do worker. Um pipe exclusivo de vida do supervisor permite ao
child desenrolar uma inferência bloqueada e executar a limpeza quando o pai
morre abruptamente. Se o daemon não permitir confirmar limpeza, o estado é
`indeterminate`, com `cleanup_status: unknown`, sem resposta promovida.

O hook existente atualiza a presença da execução no Office. `read_evidence`
contém hashes dos dados lidos pelo **supervisor e fornecidos no snapshot**;
não prova que o modelo leu cada registro. `tool_trace` registra nomes e
contagens de chamadas/resultados, sem argumentos nem conteúdo privado.
`answer_verified: false` distingue término da execução de correção da resposta.
Sem recibo do child, a contagem de chamadas pode ser desconhecida; o custo
permanece desconhecido. Esse modo não altera a delegação padrão, não habilita
file/browser/MCP, não executa subdelegação e não foi promovido por qualidade.

Provas e limitações: [relatório da integração](../research/NARA_SCOPED_TERMINAL_WORKER_GATE_2026-11-30.md).
