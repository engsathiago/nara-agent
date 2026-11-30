# Resultado negativo do gate de duas janelas

O único ensaio Qwen 4B, após o congelamento do protocolo no commit
`bf8d53f336`, terminou **bloqueado antes de qualquer entrada no computador**.
O modelo retornou o `window_id` correto do Report (`19570`), mas usou a
coordenada `[360,294]` do campo Draft, enquanto o Report exigia `[440,294]`.
Também retornou chaves de ações diferentes do formato aceito pelo
`computer_use` (`type`/`coordinates` em vez de `action`/`coordinate`). O
validador recusou o plano integralmente. Não houve clique, digitação ou
pressionamento de botão; nenhum dos dois arquivos de efeito foi criado.

As duas fixtures encerraram. A Mission ficou `running`, os dois Receipts
ficaram `pending`, e não há Verification, pois o gate parou na validação. Esse
estado pendente é uma limitação do harness negativo e deve ser tratado numa
versão futura, sem reinterpretar este ensaio. Resposta bruta e hashes estão
em `research/evidence/NARA_LLM_NATIVE_DESKTOP_V3_2026-11-29.json`.

Pré-testes: fixture compilou, 8/8 testes canônicos e 16/16 checks passaram.
O v2 de uma janela continua um sucesso limitado; este v3 **não** demonstrou
seleção e execução confiáveis entre duas janelas. Não houve segunda inferência.
