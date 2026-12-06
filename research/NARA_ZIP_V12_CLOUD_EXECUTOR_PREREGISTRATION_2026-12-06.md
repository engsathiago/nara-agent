# Pré-registro ZIP v12: professora e executor Cloud

Este documento foi fechado **antes de inferência paga v12**. A tentativa v11
ficou sem nota na prática: a primeira resposta local Qwen consumiu 55 s do
prazo efetivo de cerca de 65 s. O v12 testa uma hipótese diferente, com
`gpt-oss:120b-cloud` para gerar a candidata **e para executar baseline e
candidata**. O caso de prática, a transferência e o canário são novos; nenhum
ZIP v1–v11 será reutilizado como holdout.

## Painel e decisão

O [painel](../evals/generated_curriculum/zip_metadata_v12_preregistered.json)
tem SHA-256 `5a0929a29f02de9282a775d802c399447ec7b7de24eb56193f7f5a1f9593d7fc`.
Os ZIPs de prática, transferência e canário têm SHA-256, respectivamente,
`91ad2dd02a0d0bbf23bd486f1eaf1a456c16af3749f8305e16a74ba275b7ce30`,
`ccf4dec9d8b23f4b7f06d3353aebd73dd7a4d36c03891ebad50305a1b889ef3c`
e `d08f4ceb3e94672aaac50636316e612d5f4c8ed271e397937c1f39920bde6254`.
O oráculo local reproduziu os três manifestos e marcou 1/1 nos três.

**Ordem fixa:** gerar uma candidata inativa; exigir prática 1/1; medir
transferência baseline e candidata, nessa ordem, exigindo 0/1 e 1/1; medir
canário disjunto baseline e candidata, exigindo 0/1 e 1/1. Qualquer etapa
sem nota, empate, regressão, artefato inválido ou limite ultrapassado encerra
o ensaio. Não repetir casos observados, ajustar critérios após o resultado
ou promover skill no perfil normal. Mesmo um ganho completo aqui seria
preliminar em um caso reservado e um canário, não aprendizado geral.

## Rotas equivalentes e limites antes do envio

A chamada de estudo e cada chamada dos cinco braços de avaliação passam por
um proxy loopback. Ele exige `wire_model=gpt-oss:120b-cloud`, desativa
streaming, força temperatura `0.0` e limita tokens de saída antes de enviar
ao Ollama. Baseline e candidata usam o **mesmo** avaliador congelado,
contêiner, ferramentas, rota, temperatura e orçamento por braço. O proxy
reserva o número exato de bytes serializados de cada pedido **antes** de
qualquer chamada paga. Tokens de entrada só são conhecidos depois da
resposta; por isso o teto de bytes é o bloqueio antecipado e o teto de
tokens reportados é verificado após a chamada. Se uma resposta não trouxer
uso confiável, o proxy falha fechado e impede outra chamada.

| Fase | Chamadas máximas | Saída/chamada | Pedido/chamada | Pedidos totais | Entrada reportada | Tempo |
|---|---:|---:|---:|---:|---:|---:|
| Professora | 2 | 1.024 tokens | 64.000 bytes | 128.000 bytes | até 22.000 tokens; parar novos envios em 15.000 | 90 s |
| Executor, todos os braços | 12 | 768 tokens | 64.000 bytes | 400.000 bytes | até 120.000 tokens; parar novos envios em 100.000 | 510 s |
| **Total** | **14** | **11.264 tokens no máximo somados** | — | **528.000 bytes** | **142.000 tokens reportados no máximo** | **600 s** |

Cada chamada upstream tem timeout de 60 s. O avaliador mantém até cinco
execuções de no máximo 75 s, já sujeitas ao prazo total. Respostas da
professora exigem `finish_reason=stop`; as do executor aceitam `stop` ou
`tool_calls`. Exigimos `reported_model` igual ao ID Cloud ou a
`gpt-oss:120b`, forma observada no v10/v11. O recibo da professora deve
concordar com os campos `requested_model`, `wire_model` e `reported_model`
do proxy. O sufixo `-cloud` é ID de chamada documentado pelo
[Ollama](https://ollama.com/blog/cloud-models); o contrato comprova rota e
consistência do recibo, não a identidade criptográfica dos pesos remotos.
O custo em dólares permanece desconhecido se o Ollama não o reportar;
chamadas, bytes, tokens e tempo serão arquivados.
O avaliador histórico subtrai `prepare_seconds` e `generation_seconds` do
orçamento de 600 s. O runner v12 limita esse valor a
`min(600, preparação + geração + 510)`, deixando no máximo 510 s para a
avaliação e nunca excedendo 600 s desde o início. A conta é testada para
uma geração curta e outra de 90 s.
Antes de iniciar a avaliação, o runner verifica o hash do recibo de geração,
o hash do medidor, os três nomes de modelo, os limites e a candidata; uma
adulteração falha antes de abrir HTTP ou criar `evaluation.started`.

## Congelamento e preflight sem inferência paga

Modelo Cloud detectado no Ollama local com digest
`ac7f7a1e778577c4418f6a25e46e0b45dced6746c75422d4b343aa1495a022ed`.
Fonte ZIP SHA-256 `14b643a9323c8d73a9d5f0b8b420256d5915fc639a15ea43b708dd6b9162e97f`.
Oráculos `study_oracle_zip.py`, `study_docker_artifacts.py` e
`study_docker_runner.py`: `20ae4131cfdffffb373974d4daa1e4d3824f4d8d6c8779e4cbfe6c470fe57b01`,
`c1bbb4f908d56d8688b181d5e325b5535896e838432c77c19c721eeead2f5698`,
`781397f1087fdd73b7be9690b4b34f620aad565d13f916b3e6b0322003fa9446`.
Os avaliadores exportados de transferência e canário têm SHA-256
`c668520916921741dad1a4fadbe18f8bb95fdfb031e75fd147307c4240d74797`
e `5d85f2ae9384cffee8364afaf7cbbe1e24afa26ae6dbdae6735db1e8a9f8b84a`.
O perfil temporário `evaluation_only` tem `frozen.json` SHA-256
`420017d1a3b336f1d42d944b7f240a8a9d8db2d5e47e62cccf7e742f18b25cbc`.
O [runner](../evals/generated_curriculum/run_zip_v12.py) tem SHA-256
`3322d7e7bbbd5fae19d6779af99b0fd1690c353a87ccdaf5a8d51e6711a49ec7`.
O avaliador usa o socket isolado Colima
`/Users/fate/.colima/nara-eval/docker.sock`, imagem
`python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`,
sem rede no contêiner.

O [preflight roteado](../evals/generated_curriculum/preflight_zip_v12.py)
usou somente um servidor HTTP fictício, nunca o modelo pago. O avaliador
Docker pontuou uma tarefa **de desenvolvimento distinta do painel** com 1/1;
suas duas chamadas passaram pelo medidor com modelo Cloud, temperatura 0.0,
sem streaming, `tool_calls` e `stop`, e nenhum bloqueio. O
[recibo](evidence/zip_v12_unpaid_preflight_2026-12-06.json) tem SHA-256
`b4c0b2f84c91f35a6b115c56e82681706093550d2cd121824c7445953afcc24a`.
Nenhum marcador `generation.started` ou `evaluation.started` foi criado.
