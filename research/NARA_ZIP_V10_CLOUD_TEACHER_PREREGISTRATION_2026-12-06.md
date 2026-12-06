# Pré-registro ZIP v10: professora Cloud, executor local

Este protocolo é congelado antes de inferência do novo ensaio. O painel
[`zip_metadata_v10_preregistered.json`](../evals/generated_curriculum/zip_metadata_v10_preregistered.json)
tem SHA-256 `d277ff8912341aa6552853de96cfec7f9ab8b69f0cfede060af56b76994c2899`.
Os ZIPs de prática, transferência e canário têm, respectivamente, SHA-256
`f7fecbf9334705ee33e9b73cdf8a1386cbd300bc7d1e0dd90007b3d80044b07c`,
`c37529c8a7320651479b0a7c5383457d7299086d6dd5d5f24457890850322a00` e
`42168641b8ed08c048081fa08697a29a13696230fa25a0c1aeb6135b42b2574d`.
O oráculo local reproduziu os três resultados esperados e atribuiu 1/1 a
cada um. Nenhum caso das versões 1–9 será usado na pontuação v10.

**Hipótese:** um procedimento gerado a partir de documentação de `ZipFile`
e `ZipInfo` que some `file_size` de cada registro de `infolist()` poderá
melhorar um executor Qwen 3.5 4B em ZIPs com nomes de membros duplicados.
As duas avaliações de desenvolvimento do v9 deram zero ao Qwen sem skill
no total de bytes, embora o primeiro baseline reservado v9 tenha ficado
sem nota por timeout. Esse diagnóstico anterior escolheu a família da tarefa;
os três ZIPs v10 têm nomes e conteúdos novos.

O gerador nativo `nara mission learn-media-study` usará
`gpt-oss:120b-cloud` pelo Ollama local autenticado, somente para produzir a
candidata. O executor de **ambos** os braços será `qwen3.5:4b`, digest
`7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`,
com as mesmas ferramentas, orçamento por avaliação e contêiner Docker.
Fonte, avaliadores e imagem seguem o protocolo v9; os arquivos de oráculo
`study_oracle_zip.py`, `study_docker_artifacts.py` e `study_docker_runner.py`
têm SHA-256 `20ae4131cfdffffb373974d4daa1e4d3824f4d8d6c8779e4cbfe6c470fe57b01`,
`c1bbb4f908d56d8688b181d5e325b5535896e838432c77c19c721eeead2f5698`
e `781397f1087fdd73b7be9690b4b34f620aad565d13f916b3e6b0322003fa9446`.
A referência obtida de `inspect.getsource` das quatro funções ZIP deve ter
SHA-256 `14b643a9323c8d73a9d5f0b8b420256d5915fc639a15ea43b708dd6b9162e97f`.
O avaliador exportado só removerá a rejeição de nomes duplicados na entrada,
como no v9; o cálculo de bytes e a pontuação permanecem intactos.
Na preparação sem inferência, os executáveis exportados de transferência e
canário receberam SHA-256
`c54b39bb7153d49b386b8c8da925f3586017a5b1602e3056e22dff7ae4fd0499`
e `47148f94db52b79950d8b3305d8cb03957d51ec35ba0a6dcc4712047cc82a6fd`.
O `frozen.json` do perfil descartável tem SHA-256
`d92e50f23ee43f05e77c1178ff765e29fea7a37896e8e620e6442cc0c77785e9`.
Uma primeira inicialização do gerador falhou antes de qualquer chamada de
modelo: o processo filho não herdava `PYTHONPATH` e não importou `ruamel`.
O recibo local `cloud_usage.json` registrou zero chamadas e zero tokens.
O runner agora verifica o import no filho antes de criar o marcador de
geração; um perfil novo produziu o hash acima. Painel, fonte, oráculos,
modelos e critérios não mudaram.

**Ordem fixa e decisão:** gerar uma candidata em perfil temporário; exigir
1/1 na prática; avaliar baseline e candidata, nessa ordem, na transferência;
exigir 0/1 no baseline e 1/1 na candidata; então avaliar ambos no canário
novo e exigir novamente 0/1 e 1/1. Qualquer timeout, falha sem nota,
empate, regressão ou artefato inválido encerra o ensaio sem promoção. O
canário carrega os bytes da skill apenas no braço candidato. O perfil é
`evaluation_only`: nenhum resultado publica skill no perfil normal.

O proxy do professor permite no máximo duas chamadas Chat Completions,
1024 tokens de saída por resposta e 90 s. Interrompe novos envios após
15 mil tokens de entrada **reportados** e reprova se o total ultrapassar
22 mil; a entrada é conhecida somente após a resposta, sem reserva pré-envio.
Exige uso reportado e `finish_reason=stop`. O avaliador Qwen pode fazer até
cinco execuções de no máximo 75 s, dentro de 510 s depois da preparação.
Sem repetição de inferência ou caso pontuado. O custo monetário da Cloud
fica desconhecido se o Ollama não o reportar; tokens e chamadas serão
registrados separadamente. O resultado positivo, se ocorrer, será uma
prova preliminar em um caso reservado e um canário, sem promoção geral da
capacidade de autoaprendizado.

O runner está em
[`run_zip_v10.py`](../evals/generated_curriculum/run_zip_v10.py).
Seu SHA-256 antes da inferência é
`42af7a8bd1c4dcd4afe383e12c52a3717ea1efc037cca742f25740c00e651195`.
Preparação, geração e avaliação são fases separadas, cada uma com hash do
congelamento conferido antes de inferir.
