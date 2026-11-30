# Resultado do gate de desktop v2

O ensaio único pré-registrado passou na janela AppKit própria. O Qwen 4B,
chamado pelo `AIAgent` da Nara, devolveu JSON parseável com clique em
`[400,294]`, digitação de `nara-mouse-fixture-OK` e clique no índice AX `2`.
O validador aceitou os três alvos, e o `computer_use` de produção os executou.
O campo mostrou o texto por leitura AX. O driver não verificou o efeito do
clique no botão por si só; a fixture gravou `observed.json` com `run_id` e texto
exatos após receber Record. A Mission terminou `completed`, os dois Receipts
ficaram `confirmed/pass`, e a Verification independente ficou `pass`.

O processo da fixture terminou ao fim do ensaio. Os hashes e a resposta bruta
estão em `research/evidence/NARA_LLM_NATIVE_DESKTOP_V2_2026-11-29.json`. O
protocolo, prompt, modelo, digest e deadline de 90 s foram congelados no commit
`0dbcc4a9d1` antes da chamada. Testes focados 6/6 e check 16/16 passaram.

Este resultado demonstra **planejamento guiado por LLM e execução supervisionada
numa única janela descartável**. Não demonstra que o LLM operou ferramentas
diretamente, outros aplicativos, contas pessoais, tarefas abertas ou outras
máquinas. A falha v1 permanece registrada separadamente.
