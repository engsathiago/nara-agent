# Cliente Codex real no Memory Gateway local — 29/11/2026

Uma instância efêmera do Codex CLI v0.153.0, com configuração de usuário ignorada, conectou-se ao `nara-memory-gateway` por MCP Streamable HTTP em `127.0.0.1`. O servidor, banco, cliente e bearer token eram descartáveis em `/private/tmp`; o token não foi registrado no repositório. O Codex usou revisão automática para autorizar as chamadas MCP. Uma primeira tentativa em modo sem aprovações foi negada pelo próprio Codex, sem consultar o servidor.

A segunda execução completou `memory_search` para `JADE-2719`, `memory_get` e `memory_receipt` nessa ordem. O cliente retornou memory ID `daff31846d39456c93ba806c903f2ec2`, fonte `mission:codex-memory-gate` e receipt ID `f0202a84bd3842dc9b6df84666341729`. Uma abertura independente do `TemporalMemoryStore` confirmou o mesmo memory ID e a fonte; o recibo lista esse ID, pertence a `memory-gateway:codex-live-gate` e fixa `project:nara`. O servidor respondeu HTTP 200 à busca autenticada e foi encerrado após o ensaio.

Isso valida um cliente Codex real com três operações de leitura e proveniência em loopback. Não valida Claude, ChatGPT, Grok, contas externas, transporte remoto, escrita ou promoção de memória pelo cliente. A configuração de produção e credenciais pessoais não foram modificadas.
