# Nara Office: atividade real de ferramentas

Esta projeção usa o Experience Ledger de `mission_control` que os hooks de execução já gravam. Cada evento é ligado a uma missão e tarefa persistidas; o `worker_id` aparece apenas quando a tarefa tem exatamente um worker distinto nos leases da missão. Quando o vínculo é ambíguo ou ausente, a interface declara “Worker sem vínculo”. O Office lê pela API de plugin autenticada e pelo perfil ativo; não há watcher nem cópia do banco.

A resposta `/state` inclui no máximo 24 eventos recentes `tool.started`/`tool.completed`. A consulta seleciona apenas identificadores de missão/tarefa, tipo, status, nome seguro da ferramenta, duração e horário. `event_id` é um hash curto para chave de UI. `payload_json`, argumentos, alvo, resultado, `session_id`, `agent_id` e nomes arbitrários de ferramenta não passam para o cliente. A resposta não interpreta esta trilha como autonomia geral: só mostra chamadas ligadas a missões que os hooks registraram.

Se o ledger ficar indisponível, as missões continuam acessíveis e a seção de atividade avisa que está degradada. A API retorna `activity_available=false`, sem expor o erro interno.

Provas locais em 2026-11-29, após rebase sobre o `main` com a sala 2D: runner Python canônico, 7/7 testes; Vitest Office, 5/5; TypeScript e build do Desktop; Playwright Electron, 1/1 com missão, lease e hooks `pre_tool_call`/`post_tool_call`, além de captura em 900 px sem rolagem horizontal. As telas estão nos anexos `apps/desktop/test-results/.../office-real-activity*.png` e `office-live-worker-activity.png` do worktree de validação. O teste não usa VPS nem serviços pessoais. O ID de worker no piso quebra linha para permanecer legível em cartões estreitos.

Limite conhecido: chamadas de ferramentas fora de missões não entram nesta lista porque o ledger de missão não as atribui a worker. O Office também não inventa essas atividades a partir do estado visual.
