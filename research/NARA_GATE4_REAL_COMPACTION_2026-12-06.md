# Memória compactada com GPT-OSS Cloud — dois casos reservados

O [primeiro protocolo](NARA_GATE4_REAL_COMPACTION_PREREGISTRATION_2026-12-06.md)
foi fixado no commit `9e6cb49511` antes da inferência. Após três compactações
e reabertura do SQLite em outro processo, o modelo encontrou o registro
arquivado, pediu `content_offset=4000` e escreveu o código exato. O arquivo e
seu recibo passaram na verificação independente. A quinta chamada do modelo,
que deveria produzir a resposta final, foi barrada pelo teto de 47 mil tokens
de entrada já reportados. O runner inicial marcou `passed` por exigir apenas
artefato e missão; essa nota era incompleta. O
[recibo bruto v1](evidence/gate4_compaction_live/v1_raw.json) preserva o erro
de adjudicação e o limite observado: quatro chamadas encaminhadas,
47.420 tokens de entrada, 963 de saída e três negativas locais. O resultado
correto do primeiro caso é **parcial**, sem promoção.

O [segundo protocolo](NARA_GATE4_REAL_COMPACTION_V2_PREREGISTRATION_2026-12-06.md)
foi fixado no commit `e1f1002a01` antes de um novo caso, com marcador e código
novos. O oráculo passou a exigir turno final concluído sem falha nem negativa
de orçamento. O proxy reservou até sete chamadas para o agente com ferramentas,
zero para chamadas auxiliares, 400 tokens de saída por resposta e 100 s. A
entrada era conhecida após cada resposta: o corte preventivo era 80 mil tokens
reportados e o limite de nota, 95 mil; não se trata de reserva atômica antes
do envio.

No segundo caso, `gpt-oss:120b-cloud` fez busca, abriu o registro com offset
zero, pediu a segunda página com offset 4000, escreveu o código, leu o arquivo
e encerrou o turno com `finish_reason=stop`. O arquivo coincidiu exatamente
com o oráculo SHA-256, uma escrita ficou `confirmed`, o artefato CAS recebeu
verificação independente `pass`, a missão terminou `completed` e a projeção
foi reconstruída sem divergência. Houve seis chamadas medidas, todas do
agente principal, nenhuma negativa: 74.227 tokens de entrada e 588 de saída
reportados pelo Ollama. O [recibo v2](evidence/gate4_compaction_live/v2.json)
registra as chamadas, notas e hashes.

Esta prova mostra decisão real do LLM para recuperar uma página arquivada e
usar o dado em um artefato verificável após reinício de processo. O resumo das
três compactações foi roteirizado para omitir a resposta; o runner associou o
artefato à missão. Um caso positivo não demonstra qualidade geral de memória,
resumo gerado por LLM, ganho estatístico entre sessões ou associação automática
de entregas. O Gate 4 global permanece aberto.
