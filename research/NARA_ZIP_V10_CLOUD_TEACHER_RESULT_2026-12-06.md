# ZIP v10: geração Cloud interrompida antes da avaliação

O [protocolo congelado](NARA_ZIP_V10_CLOUD_TEACHER_PREREGISTRATION_2026-12-06.md)
exigia uma candidata gerada por `gpt-oss:120b-cloud`, prática 1/1,
transferência baseline 0/1 e candidata 1/1, e canário novo com o mesmo ganho.
O perfil era temporário e a promoção no perfil real estava proibida.

## Resultado observado

O primeiro acionamento falhou no processo filho antes de qualquer inferência
porque `PYTHONPATH` não foi herdado. O [recibo de zero chamadas](evidence/zip_v10_cloud_teacher_2026-12-06/zero_call_usage.json)
registra 0 chamadas e 0 tokens. Corrigimos apenas esse defeito do harness,
verificamos imports no filho e congelamos outro perfil antes da inferência.
Os casos, oráculos, modelos, limites e critérios continuaram idênticos.

No único acionamento Cloud efetivo, o proxy enviou `gpt-oss:120b-cloud` ao
endpoint Ollama e recebeu uma resposta válida. O [medidor](evidence/zip_v10_cloud_teacher_2026-12-06/cloud_usage.json)
registrou 1 chamada, 2.881 tokens de entrada, 503 de saída, `finish_reason=stop`,
0 recusas do proxy e 0 timeout. A [saída arquivada](evidence/zip_v10_cloud_teacher_2026-12-06/generation.json)
criou uma candidata inativa. Porém o modelo **reportado** na resposta e no
recibo Nara foi `gpt-oss:120b`, diferente do identificador Cloud exigido.
O Ollama pode normalizar o nome na resposta; este ensaio não prova a identidade
do backend além do modelo enviado pelo proxy. A condição pré-registrada era
igualdade exata do recibo, então a candidata foi descartada.

Prática, transferência e canário **não foram executados nem pontuados**.
Não há nota baseline para interpretar como zero, ganho observado ou skill
promovida. O custo em dinheiro não foi fornecido pelo Ollama (`cost_usd=null`);
as chamadas e tokens acima são o custo observável. O [recibo compacto](evidence/zip_v10_cloud_teacher_2026-12-06/receipt.json)
contém os hashes SHA-256 dos artefatos brutos e do congelamento.

## Correção de procedência

O cliente do plugin privilegiava `response.model` como `model` do resultado.
Isto é útil para o nome reportado pelo provedor, mas ocultava a diferença
entre o modelo configurado, o modelo enviado e o nome devolvido. O recibo de
estudo agora conserva `model_route` com `requested_model`, `wire_model` e
`reported_model` quando a chamada passa por uma rota auxiliar. O campo
`model` mantém o significado anterior; a alteração apenas acrescenta
procedência, sem reclassificar este ensaio ou executar novamente o v10.

Para obter prova de transferência da Fase 3, será necessário pré-registrar
outro painel novo, com um contrato explícito para a possível normalização do
nome pelo provedor, e executar todas as etapas. O v10 permanece negativo e
seus casos não devem ser reutilizados como holdout novo.
