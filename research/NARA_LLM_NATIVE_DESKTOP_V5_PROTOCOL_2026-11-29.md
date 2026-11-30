# Gate v5 pré-registrado: Nara cloud escolhe uma janela própria

Hipótese nova após os v3/v4 negativos: o `AIAgent` da Nara, usando a rota
`ollama-cloud` com `glm-5.3-flash:cloud` solicitado diretamente, devolve o
objeto JSON exigido para escolher Report entre duas janelas AppKit próprias.
A Nara receberá apenas objetivo, IDs, títulos e rótulos dos botões. O prompt
e parser são os mesmos do v4; não recebem coordenadas. Depois da seleção,
o executor captura AX fresca e calcula clique, texto e botão de forma
determinística. O modelo não recebe ferramenta direta de desktop.

Uma única inferência é permitida, com prazo rígido de 90 segundos. O root novo
é `/private/tmp/nara-llm-semantic-window-v5-glm53flash`. A invocação é
`NARA_CLOUD_PROBE_ENV_FILE=/Users/fate/.athena/.env scripts/nara-python -m evals.native_mouse.semantic_window_cloud_v5 --root
/private/tmp/nara-llm-semantic-window-v5-glm53flash`. Não alterar prompt,
parser, modelo, código, prazo ou critério após observar a resposta; não
repetir inferência. Uma falha de visibilidade antes do modelo será registrada
separadamente; não vira prova de seleção. A credencial local da Athena só é
lida em memória pelo subprocesso da Nara, em `NARA_HOME` temporário; nenhuma
credencial entra no prompt, linha de comando ou artefato. O custo em USD pode
permanecer desconhecido.

Passa somente se: (1) a resposta do `AIAgent` concluir em exatamente uma
chamada e for JSON com somente `window_id` inteiro do Report; (2) o executor
usar a captura AX fresca da janela selecionada; (3) leitura AX confirmar o
texto exato no Report; (4) marker próprio do Report contiver run ID, janela
e texto exatos; (5) Draft continuar sem texto nem marker; (6) Mission
`completed`, dois Receipts `confirmed/pass` e Verification independente
`pass`. Se falhar, nenhuma capacidade desktop é promovida. O modelo solicitado
é registrado, mas a API não atesta o modelo efetivamente servido; mesmo um
sucesso não provará a identidade exata do modelo nem controle arbitrário do PC.

Provas anteriores não serão regraduadas. O v4 Qwen 4B retornou o ID correto
em formato inválido e não executou input. Um teste sintético separado desta
fase demonstrou que o `AIAgent` Nara chegou à Ollama Cloud e recebeu JSON de
`glm-5.3-flash:cloud` em uma chamada, sem desktop.

Hashes SHA-256 congelados antes da inferência:

- `semantic_window_cloud_v5.py`: `3cdb790b69f472472fe908c0cac40c0e49004527135e292c9d46e04d88622e31`
- `semantic_window_gate.py` (prompt, parser e executor): `ac1e09b87e8bb25baf53e7314ff5c110aeda68374b3b106a2f9e677c952a2f1d`
- `fixture_multi.m`: `757e6eccb5307afa08e64caa769e15a155cdb7c9972b65106b3b41937605139c46`
