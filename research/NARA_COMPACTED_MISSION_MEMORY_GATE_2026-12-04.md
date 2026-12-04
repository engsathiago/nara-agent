# Memória arquivada em missão após três compactações — 04/12/2026

Um teste vertical encontrou uma falha de produção: `session_search` aceitava
`content_offset` pela ferramenta registrada, mas o executor inline do
`AIAgent` não repassava esse argumento. A mesma missão com a versão anterior
terminou com `Archive paging unavailable.`. A correção encaminha o argumento.

Na execução verde, um primeiro processo criou 36 trocas sintéticas e chamou
três vezes o compressor real com resumos roteirizados. O dado necessário saiu
do contexto ativo e ficou em uma linha arquivada. Outro processo abriu o mesmo
SQLite; o `AIAgent` real com respostas de modelo roteirizadas buscou a linha,
leu a segunda página e usou o código recuperado para gravar um arquivo pela
ferramenta real. O teste verificou bytes, SHA-256, recibo da escrita, mesmo
turno no Experience Ledger, artefato CAS registrado pela API e verificação
independente antes de concluir a missão.

O teste está em `tests/plugins/mission_control/test_compacted_memory_mission.py`.
Quatro testes focados e os 16 checks de `scripts/check --staged` passaram no
commit de código. Um ensaio exploratório com Ollama local não concluiu: o
modelo enviou `queries` no lugar de `query`. A prova verde não mede se um
modelo real escolhe a busca e a paginação, nem a precisão da memória em tarefas
variadas. A fixture registra o artefato explicitamente; associação automática
de entregas continua aberta.
