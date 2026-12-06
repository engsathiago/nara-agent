# ZIP v11: candidata gerada, prática sem nota

O [pré-registro](NARA_ZIP_V11_CLOUD_ROUTE_PREREGISTRATION_2026-12-06.md)
congelou painel novo, identidade da rota Cloud, Qwen 3.5 4B nos dois braços,
oráculos e limites antes da inferência. Todos os arquivos deste recibo estão
em [`research/evidence/zip_v11_cloud_route_2026-12-06`](evidence/zip_v11_cloud_route_2026-12-06/).

## Geração e procedência

Uma chamada ao `gpt-oss:120b-cloud` via Ollama local criou a candidata
inativa `176317a4f482ade95cc1`. O proxy registrou `wire_model` igual ao ID
Cloud e `reported_model=gpt-oss:120b`; o recibo Nara registrou o mesmo
`reported_model` e `requested_model=wire_model=gpt-oss:120b-cloud`. Isto
passou exatamente o contrato de identidade pré-registrado. O Ollama reportou
2.881 tokens de entrada, 472 de saída, `finish_reason=stop`, sem timeout ou
negações. O custo monetário veio `null`; chamadas e tokens são o custo
observável. [Uso](evidence/zip_v11_cloud_route_2026-12-06/cloud_usage.json),
[saída do estudo](evidence/zip_v11_cloud_route_2026-12-06/generation.json)
e [candidata](evidence/zip_v11_cloud_route_2026-12-06/candidate.json) foram
arquivados com seus hashes originais.

## Avaliação local

A primeira execução foi a **prática da candidata**. O processo avaliador
encerrou sem nota após aproximadamente 65 s; o [resultado](evidence/zip_v11_cloud_route_2026-12-06/result.json)
registra `score=null`, `status=failed`. O [recibo de falha](evidence/zip_v11_cloud_route_2026-12-06/failure.json)
tem SHA-256 `83e85d67436b2a35c0924cc31be3206d3e2b1458104b5a342336491b7f20ca9c`.
Transferência e canário não começaram. Não existe baseline pontuado, ganho
demonstrado nem skill promovida. A prática não foi repetida e o painel v11
permanece consumido para holdout futuro.

## Diagnóstico limitado aos logs existentes

O [log do agente](evidence/zip_v11_cloud_route_2026-12-06/profile_logs_agent_log.txt)
mostra início do contêiner às 17:21:15.460, primeira chamada Qwen às
17:21:15.733 e retorno às 17:22:10.735: cerca de **55 s** para 3.131 tokens
de entrada e 261 de saída. A primeira ferramenta terminal terminou em
0,30 s às 17:22:11.121. O [stderr do supervisor](evidence/zip_v11_cloud_route_2026-12-06/stderr.txt)
mostra `TimeoutExpired` do filho após 64,97 s. Assim, a latência da primeira
resposta Qwen consumiu a maior parte do orçamento antes de uma segunda
chamada; criação do contêiner e a primeira ferramenta foram rápidas. Esses
logs não mostram a duração de uma segunda chamada nem a correção do
procedimento, e não justificam converter o timeout em nota zero.

Uma próxima tentativa pode testar uma hipótese diferente com executor Cloud
igual nos dois braços, em painel novo e limites totais pré-registrados.
