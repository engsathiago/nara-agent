# Mouse e texto em janela nativa própria — 29/11/2026

A bancada opt-in `evals/native_mouse/run_gate.py` compila uma pequena janela AppKit
própria e usa o caminho real `model_tools` → `computer_use` → `cua-driver` da
Nara. Ela localiza PID, título e `window_id` exatos, captura AX, clica no campo
por coordenada local calculada, digita `nara-mouse-fixture-OK` e aciona o botão
Record. A própria janela só grava `observed.json` no handler do botão. A
verificação lê esse arquivo fora do driver e exige o texto e o ID da execução
exatos.

A execução em perfil temporário passou: a digitação retornou `effect=confirmed`
com leitura de volta do campo; o botão retornou `effect=unverifiable`, mas o
arquivo independente apareceu com SHA-256
`d334ae2951bd37f065b26a601f6b347bc9f8f301ffdb7ece6280e39fbbb3e577`.
A missão foi reaberta como `completed`, com 11 eventos, dois recibos `confirmed`,
verificação `pass` e artefato SHA-256
`1183bbce08a8b1fc4f4e1354d8b60292bcc20a1ee53cad414865ce0262267201`.
A janela e a sessão do driver foram encerradas. A prova bruta local está em
`/private/tmp/nara-native-mouse-live-v1/`; o recibo compacto e portátil está em
`research/evidence/NARA_NATIVE_MOUSE_TEXT_GATE_2026-11-29.json`.

Na investigação anterior à bancada, AXPress diretamente no campo falhou com
`-25206`. A ferramenta recomendou fallback por pixel. Um primeiro ponto fora
da janela foi recusado sem efeito; o segundo foi entregue como `unverifiable`,
e a digitação posterior confirmou o foco. A bancada final calcula o ponto local
a partir dos limites da janela/campo, sem repetir um clique já confirmado. O
`nara computer-use doctor` reportou Acessibilidade e Gravação de Tela concedidas
e `overall=ok`; também mostrou CLI `0.21.0` e health report do aplicativo
`0.23.2`, discrepância que merece manutenção separada. A UI do Orca não abriu
(`runtime_open_timeout`), mas não participou do caminho da Nara.

A prova cobre uma janela nativa controlada e ação escolhida pelo harness. Não
prova escolha autônoma de alvo por LLM, apps arbitrários, sites externos nem
permissões em outras máquinas.

## Fallback de coordenadas corrigido

A resposta de `capture(mode=ax)` agora inclui `coordinate_fallback` apenas para
elementos de uma janela macOS exata cuja geometria AX e imagem concordam. A
coordenada é calculada em pixels locais da janela; o resumo deixa de recomendar
incorretamente pontos globais nessa situação. A ferramenta não repete cliques por
conta própria. O gate v2 usou o ponto `[400, 294]` emitido pela Nara, conferiu a
geometria independentemente e passou novamente: missão `completed`, 11 eventos,
dois recibos `confirmed`, verificação `pass`, artefato SHA-256
`d7f6c60fdd0aaa7bf219ab8b38b7fd915a2383e04432f519856f99fb15b5d518`.
Prova local: `/private/tmp/nara-native-mouse-live-v2/`. O aviso genérico de
escala para outras plataformas e capturas permanece inalterado.

A integração foi repetida sobre a `main` `e9b2f10a9b`, preservando o
planejador LLM delimitado adicionado ao mesmo harness. O ramo determinístico
usou `coordinate_fallback=[400, 294]` e passou novamente: missão
`completed`, 11 eventos, dois recibos `confirmed`, verificação `pass`,
artefato SHA-256
`9764c4a41794b7c090a658a8708ef18f2f498fb498671167b1187341ffe0e85f`.
Prova local: `/private/tmp/nara-native-mouse-live-v3/`.
