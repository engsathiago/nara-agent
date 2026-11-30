# Gate v4 pré-registrado: seleção semântica de janela

O v3 mediu plano completo de ações e falhou. O v4 mede outra hipótese: o
`AIAgent` recebe somente títulos, rótulos dos botões e IDs das duas janelas
AppKit próprias e escolhe **um ID**. Não recebe coordenadas nem define ações.
Antes de qualquer input, o harness exige que o ID seja o da janela `Nara
Report Fixture`, captura novamente a árvore AX dessa janela e calcula o centro
do campo e o índice do botão Record. O executor envia as ações pelo
`computer_use` de produção. A janela `Nara Draft Fixture` deve permanecer sem
texto e sem marker. O modelo não recebe ferramentas diretas nem dados de apps
externos. Esta é uma escolha semântica supervisionada, não autonomia geral.

O protocolo congela uma inferência local de `qwen3.5:4b`, digest
`7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`,
endpoint `http://127.0.0.1:11434`, prazo rígido de 90 s, comando
`scripts/nara-python -m evals.native_mouse.semantic_window_gate --root
/private/tmp/nara-llm-semantic-window-v4-qwen4b`. O diretório deve ser novo.
Não ajustar prompt, código, modelo, deadline ou critérios após ver a resposta;
não repetir a inferência. Os recibos anteriores não serão regraduados.

Passa somente com JSON `{"window_id": inteiro}` do Report, ações calculadas
da captura AX fresca, texto confirmado por AX, marker próprio do Report com
run ID e texto exatos, campo Draft sem texto e marker Draft ausente, Mission
`completed`, dois Receipts `confirmed/pass` e Verification independente `pass`.
O driver pode relatar efeito do clique como `unverifiable`; o marker próprio
deve confirmá-lo. Falha em qualquer item mantém a capacidade não promovida.

Pré-teste determinístico, sem LLM, passou em duas janelas: Mission completed,
Receipts e Verification confirmados, marker Report gravado, campo e marker
Draft inalterados. SHA256 do `result.json` desse pré-teste:
`bcfe7c3534154f63c52c2698f617fee4ab1c83c3816b98d024e1f031609ebcd3`.
Testes canônicos focados 5/5 e `scripts/check` 16/16 passaram.

SHA256 de código congelado:

- `semantic_window_gate.py`: `ac1e09b87e8bb25baf53e7314ff5c110aeda68374b3b106a2f9e677c952a2f1d`
- `two_window_gate.py`: `073ad901a4d3bfb827f27004f2e15e5e251834b46d8281b30a58f5f6bbc97bcf`
- `fixture_multi.m`: `757e6eccb5307afa08e64caa769e15a155cdb7c9972b65106b3b41937605139c`
- `test_semantic_window_gate.py`: `87e41cf2cb77c2deae7bbedec0a997556c08a98833e95a350f4e3d6127639c46`
