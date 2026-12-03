# Modelo cloud: seleção e ações em duas janelas próprias — 03/12/2026

O gate `evals.native_mouse.two_window_cloud_action_gate` executou a partir de
`619c633c7633743b56abdcce04a64ee0b4f0af21`, com o novo planner na árvore
de trabalho. Usou um perfil Nara descartável, duas janelas AppKit em processos
próprios e uma chamada de `AIAgent` ao modelo solicitado
`glm-5.3-flash:cloud` pelo provider `ollama-cloud`. A identidade do modelo
servido não foi atestada e o custo monetário ficou desconhecido.

O modelo recebeu apenas o objetivo e os alvos AX das duas janelas controladas.
Retornou `window_id` de Report e três ações: clicar no campo, digitar
`nara-mouse-fixture-OK` e pressionar Record. O validador conferiu janela,
coordenada, texto e botão antes de qualquer input. A execução usou o
`computer_use` do runtime real. Leitura AX fresca confirmou o texto; o app
gravou o marcador somente após o botão. Draft manteve o campo vazio e não
gravou marcador. O driver classificou o botão como `unverifiable`; o marcador
independente confirmou seu efeito sem repetir o clique.

Resultado: `passed`, missão `completed`, 11 eventos; os dois recibos foram
reabertos do banco com efeito `confirmed` e verificação `pass`. A verificação
independente concluiu `pass`. Os dois processos AppKit terminaram. Varredura
dos 2.065 arquivos do perfil/ensaio não encontrou os bytes da credencial
(zero erros de leitura). Cinco testes focados passaram, cobrindo o planner,
validação e os gates vizinhos. O
[recibo compacto](evidence/NARA_LLM_TWO_WINDOW_CLOUD_ACTION_2026-12-03.json)
contém hashes dos resultados locais em
`/private/tmp/nara-two-window-cloud-actions-20261203-a`.

Esta prova cobre uma execução supervisionada sobre duas janelas descartáveis
da própria Nara. Os alvos AX foram previamente reduzidos pelo harness; não
mede descoberta livre de aplicações, robustez em interfaces arbitrárias,
repetibilidade estatística, nem autonomia geral do Desktop. A chave de Ollama
Cloud foi lida apenas no processo do planner, de arquivo local do operador;
não foi publicada.
