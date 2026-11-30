# Modelo local escolhendo ações de desktop — gate v1

O gate opt-in `evals/native_mouse/llm_gate.py` chama o `AIAgent` real da Nara,
com Ollama local e sem ferramentas diretas, para planejar três ações a partir
da árvore AX de uma janela AppKit própria. O executor valida o plano antes de
enviar qualquer ação ao `computer_use` de produção. A janela só emitiria
`observed.json` após digitação e clique no botão Record, com verificação fora
do driver. O modelo não recebeu observações de outros aplicativos.

As três tentativas seguiram o mesmo código e fixture congelados. Com
`qwen3.5:4b`, digest `7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`,
o modelo devolveu `coordinate:[null,null]` e `element:0`. O validador bloqueou
o plano antes de executar mouse ou teclado. A variante 27B de contexto 16K
foi recusada pelo `AIAgent` por não atender ao mínimo de 64K; não houve chamada
ao modelo. A variante 27B de 64K, digest
`7efe846638615f7319f8e1a6af4bb5bab55a97143dbcea5b369710c7ad88165d`,
não respondeu em mais de três minutos. O processo próprio recebeu SIGINT
depois da confirmação de PID/comando, e a janela fixture foi encerrada. Nenhum
`observed.json` foi produzido nas três tentativas.

Os testes focados passaram 4/4 e `scripts/check --staged` passou 16/16.
O recibo `research/evidence/NARA_LLM_NATIVE_DESKTOP_V1_2026-11-29.json` registra
hashes de código, modelo, resposta e resultados. Este gate **não** prova
planejamento de desktop bem-sucedido por LLM. O próximo ensaio deverá versionar
um prompt com alvos acessíveis explícitos e um timeout real do provedor; as
notas de v1 permanecem negativas.

Depois do ensaio v1, o harness ganhou um prazo rígido de 90 segundos para o
planner em processo próprio, com encerramento apenas desse grupo e limpeza
da janela. O teste de timeout real passou, junto dos seis testes focados do
gate. Essa correção ainda não foi repetida com LLM real e não altera as
notas nem os hashes do ensaio v1. `run_budget_seconds` é um orçamento de
turno, não um limite rígido para um stream lento.
