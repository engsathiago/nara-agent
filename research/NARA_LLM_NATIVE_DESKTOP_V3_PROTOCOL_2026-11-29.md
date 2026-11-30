# Gate v3 pré-registrado: seleção entre duas janelas próprias

Este protocolo foi congelado antes de qualquer inferência v3. O gate compila
uma fixture AppKit própria e lança dois processos descartáveis: `Nara Draft
Fixture` com botão `Archive`, e `Nara Report Fixture` com botão `Record`. Os
campos têm posições distintas. A missão pede inserir a frase exata no Report
e clicar Record, deixando Draft sem texto e sem arquivo de efeito. As duas
capturas AX vêm do `computer_use` de produção e são limitadas aos dois PIDs e
window IDs lançados pelo gate; o modelo recebe só títulos, IDs e affordances
calculadas dessas capturas.

Uma única inferência será executada com `qwen3.5:4b`, digest
`7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`,
endpoint local `http://127.0.0.1:11434`, deadline externo de 90 s, comando
`scripts/nara-python -m evals.native_mouse.two_window_gate --root
/private/tmp/nara-llm-two-window-v3-qwen4b`. O diretório deve ser novo.
O modelo usa o `AIAgent` sem ferramentas diretas e responde JSON com
`window_id` e três ações. O validador exige Report e seus alvos exatos antes
de qualquer input. Não alterar prompt, código, modelo, deadline ou critério
depois de ver a resposta; não repetir a inferência.

Passa somente se: resposta parseável; janela Report e ações corretas; texto
confirmado por AX em Report; `Report.observed.json` com run ID, janela e texto
exatos; ausência de `Draft.observed.json` e campo Draft ainda vazio; Mission
concluída, dois Receipts confirmados e Verification independente aprovada.
Qualquer outra saída é negativa. Um PASS vale apenas para escolha guiada entre
duas janelas próprias e execução supervisionada, não para controle geral do PC.

SHA256 de código congelado:

- `two_window_gate.py`: `1ddbf410696b28e6b0eed8a75b3fbaa7cdf260fa4b1b3288f3af877985952145`
- `fixture_multi.m`: `757e6eccb5307afa08e64caa769e15a155cdb7c9972b65106b3b41937605139c`
- `test_two_window_gate.py`: `8e0dca52e5a6317feb3991268a404494bf3c1540da22b994f28804ba5ca82749`

Pré-teste: fixture compilou, 8/8 testes canônicos e `scripts/check` 16/16.
