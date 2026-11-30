# Resultado positivo delimitado: duas janelas próprias com Nara Cloud

O código e protocolo v6 foram congelados no commit
`35f7829f2686c9611a9da8c4a1568ff56058c288` antes da inferência. O
pré-teste determinístico já havia passado. A única inferência pelo `AIAgent`
da Nara na rota `ollama-cloud` concluiu em uma chamada e devolveu o JSON
válido `{"window_id": 19810}`. O ID correspondia ao Report observado; Draft
era 19807. O modelo solicitado/registrado foi `glm-5.3-flash:cloud`, sem
atestado do servidor para o modelo efetivamente servido. O custo ficou
`unknown`.

Depois da seleção, o executor relistou as janelas e obteve uma captura AX
válida do PID/título próprios do Report antes de qualquer input. O
`computer_use` de produção focou o campo, digitou
`nara-mouse-fixture-OK`, e a leitura AX confirmou o texto. O driver marcou
o efeito do clique Record como `unverifiable`, mas o marcador independente
escrito pela fixture confirmou run ID, janela e texto exatos. O campo Draft
ficou inalterado e seu marker ausente. A missão terminou `completed` com
11 eventos; os dois Receipts ficaram `confirmed/pass`, e a Verification
independente `pass`. O artefato de evidência foi endereçado por SHA-256.
O store isolado preserva o ID de missão `owned-semantic-window-v4` do harness
reutilizado; o root, sessão do modelo, código e protocolo identificam este
ensaio como v6. Não houve compartilhamento de estado entre as tentativas.

Isto demonstra **seleção semântica por Nara AIAgent cloud e execução guiada
entre duas janelas AppKit próprias**, com ações calculadas de AX fresca e
verificação independente. Não demonstra controle de aplicativos arbitrários,
modelo cloud efetivamente servido, custo total, confiabilidade em muitas
tentativas ou autonomia geral do desktop. O v5 continua negativo; seus
resultados não foram regraduados. Nenhuma repetição v6 foi feita.

O root isolado da execução continha 2.065 arquivos; uma inspeção local
encontrou zero ocorrências da credencial neles. Nenhum valor da chave foi
impresso. Os hashes e estados estão no recibo
`research/evidence/NARA_LLM_NATIVE_DESKTOP_V6_2026-11-29.json`.
