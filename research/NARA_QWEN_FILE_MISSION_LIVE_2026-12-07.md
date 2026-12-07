# Missão de arquivo com Qwen real — 07/12/2026

Repeti em `main` (`2dac69312f`) o percurso que falhou em 04/12, após a
correção do contrato de arquivo. O ensaio usou um perfil e workspace
descartáveis, o modelo local `qwen3.5:4b` via Ollama em
`http://127.0.0.1:11434/v1`, dois turnos reais pelo chat do gateway e o
dispatcher/worker reais. Não usou credencial de conta: a chave no perfil de
teste é apenas o placeholder exigido pelo adaptador OpenAI-compatible local.

O primeiro turno pediu uma missão com critério de caminho absoluto e SHA-256.
O segundo pediu a tarefa para gravar exatamente `Total: 42.` no arquivo. O
modelo criou uma missão e um cartão canônico. O dispatcher admitiu um worker,
que concluiu o cartão. O verificador releu os bytes no destino, confirmou o
SHA-256 `21154c16a35102ec6a03aa90b86bbfe4fe0380b3ebaf21ad6bc09051f5b951b0`,
registrou artefato e passou a mesma missão para `completed`. O processo levou
177,74 s. Ambos os turnos tiveram recibos terminais e o cartão terminou `done`.

O [recibo JSON](evidence/qwen-file-mission-live-2026-12-07.json) é uma cópia
do resultado do piloto, com SHA-256
`62eb8c7d8df3d64a89184fb2dd09b8b58e02c585e42bb302eec4dbd6db72a2ec`.
O arquivo de destino foi também relido fora do verificador e teve o hash
esperado. Este é um sucesso em um caso determinístico com LLM real; não mede
confiabilidade repetida, síntese livre, múltiplas tarefas, UI Electron ou
outros tipos de efeito.
