# Pré-registro ZIP v11: rota Cloud e transferência local

Este documento foi fechado antes de qualquer inferência v11. O painel
[`zip_metadata_v11_preregistered.json`](../evals/generated_curriculum/zip_metadata_v11_preregistered.json)
tem SHA-256 `1ac954442adb3b7d92770b9360d59362945362acf10516405432c1df1299e410`.
Os ZIPs de prática, transferência e canário têm SHA-256, respectivamente,
`76f1bb76099c945553850ef228daca1d556f07c12aeaadeda91cfca29fbdbf94`,
`b97ed439426f743ec1b4a87017be0a9137986d60ef20b344d431565099372653`
e `88d2e6c5b17fa34ec29300cc2eca545db89fce4a38a80a096c179299e9aef049`.
O oráculo local reproduziu os três manifestos e atribuiu 1/1 a cada um.
Os nomes e conteúdos são novos frente aos painéis v1–v10; nenhum caso
anterior será tratado como holdout novo.

**Hipótese:** a candidata gerada a partir da documentação Python de
`ZipFile.infolist()` e `ZipInfo.file_size` ajuda o Qwen 3.5 4B a somar
corretamente registros ZIP de mesmo nome, sem perder nomes repetidos.
A professora é `gpt-oss:120b-cloud`, solicitada pelo Ollama local. O
executor dos dois braços é `qwen3.5:4b`, digest
`7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`,
com ferramentas, orçamento e contêiner idênticos. O perfil temporário é
`evaluation_only`; não haverá promoção no perfil real.

**Identidade da professora:** o proxy local exigirá que cada payload traga
`model=gpt-oss:120b-cloud` e arquivará `wire_model` e o `reported_model` da
resposta. O recibo Nara deve registrar `model_route.requested_model` e
`model_route.wire_model` como `gpt-oss:120b-cloud`, e
`model_route.reported_model` igual ao nome recebido pelo proxy e ao campo
`model` do recibo. Antes da inferência, aceitamos somente os nomes reportados
`gpt-oss:120b-cloud` ou `gpt-oss:120b`: a primeira forma conserva o ID enviado;
a segunda foi observada no [recibo v10](NARA_ZIP_V10_CLOUD_TEACHER_RESULT_2026-12-06.md)
quando o wire era Cloud. Essa regra verifica a rota e a coerência do recibo;
não assume que os nomes sejam pesos idênticos nem prova criptograficamente
qual backend processou o pedido. A [documentação Ollama](https://ollama.com/blog/cloud-models)
usa o sufixo `-cloud` como ID de chamada no endpoint local.

**Ordem e decisão:** gerar uma única candidata em perfil isolado; exigir 1/1
na prática; medir transferência baseline e candidata, nessa ordem, exigindo
0/1 e 1/1; então medir canário disjunto baseline e candidata, exigindo
0/1 e 1/1. Qualquer estágio sem nota, timeout, empate, regressão, falta de
procedência ou artefato inválido encerra o ensaio. Não reavaliar um caso
observado para convertê-lo em holdout nem mudar limites após ver resultados.
Um ganho completo seria preliminar em um caso reservado e um canário, não
uma prova de aprendizado geral.

**Limites:** no máximo duas chamadas Cloud Chat Completions, até 1024 tokens
de saída por chamada, 90 s; exigir uso reportado e `finish_reason=stop`.
Parar novos envios após 15 mil tokens de entrada reportados e rejeitar se
o total superar 22 mil. A entrada só é conhecida após resposta, portanto
não há reserva pré-envio. O custo monetário será desconhecido se o Ollama
não o informar. Qwen poderá executar até cinco braços de no máximo 75 s
dentro de 510 s após preparação. Sem repetição de inferência.

**Executor local verificado:** o supervisor usa diretamente
`/Users/fate/.colima/nara-eval/docker.sock` com
`/Users/fate/.nara-eval-docker` como configuração, não o contexto Docker
global. O daemon no socket respondeu versão `29.5.2`. A imagem do protocolo
é `python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`.
O contexto global chamado `nara-eval` não está registrado nesta máquina;
isso não altera o socket usado pelo avaliador nem a nota.

**Congelamento:** fonte `inspect.getsource` das quatro funções ZIP tem
SHA-256 `14b643a9323c8d73a9d5f0b8b420256d5915fc639a15ea43b708dd6b9162e97f`.
Os oráculos `study_oracle_zip.py`, `study_docker_artifacts.py` e
`study_docker_runner.py` têm SHA-256
`20ae4131cfdffffb373974d4daa1e4d3824f4d8d6c8779e4cbfe6c470fe57b01`,
`c1bbb4f908d56d8688b181d5e325b5535896e838432c77c19c721eeead2f5698`
e `781397f1087fdd73b7be9690b4b34f620aad565d13f916b3e6b0322003fa9446`.
Os avaliadores exportados de transferência e canário têm SHA-256
`9514ec7781445205144337d7a939d51af8c9e1cdf03e316530735c6e4e5cce30`
e `9aea3021d60f74150fe940b53ec02f192e04aaee0543ae0ce5e6c2ec6fe965f3`.
O `frozen.json` do perfil descartável tem SHA-256
`57eaeb82daf0fe020a684f347774e5f24e1079df2c1681a7bff5aea10679dd80`.
O [runner](../evals/generated_curriculum/run_zip_v11.py) tem SHA-256
`4893068774e2cb9705594b9ab5a1acb4d4f89675d18a63d3679e11d9195311cb`.
