# Resultado do gate de duas janelas v5

O protocolo e código foram congelados no commit `d0ae9371dedefe83f641d1b230114d1c0c643249`
antes da inferência. Houve uma única chamada pelo `AIAgent` da Nara na rota
Ollama Cloud. O modelo solicitado e registrado foi `glm-5.3-flash:cloud`; o
servidor não atestou a identidade efetivamente servida. A resposta foi o JSON
válido `{"window_id": 19747}`, correspondente ao Report observado, com
`completed=true` e `api_calls=1`. O custo permaneceu `unknown`.

O executor então pediu uma **captura AX fresca** da janela Report, antes de
qualquer mouse ou teclado. O `cua-driver get_window_state` retornou vazio
pelo transporte MCP e o fallback CLI também não forneceu o `AXWindow`
esperado: `expected one owned AXWindow 'Nara Report Fixture', found 0`.
A observação anterior ao modelo tinha listado ambas as janelas por PID/título
e criado o contexto da escolha, mas o harness não registrou uma nova
`list_windows` no instante da falha; portanto não é possível afirmar que a
janela ainda estava visível nesse instante. Ambas as fixtures foram encerradas
na limpeza. Nenhuma ação foi despachada, nenhum marker foi criado, Mission
terminou `failed`, Receipts ficaram sem efeito e Verification `fail`.

Um replay separado **sem LLM e sem input** também encontrou capturas AX vazias
já na observação inicial (`AXButton 'Archive'` ausente). Isso indica
instabilidade do caminho AX/visibilidade nesta sessão, mas não demonstra causa
determinística nem autoriza regraduar o v5. A prova de seleção JSON passou;
o gate de execução desktop completo ficou **negativo** e não foi repetido.

Hashes e estados estão em `research/evidence/NARA_LLM_NATIVE_DESKTOP_V5_2026-11-29.json`.
Uma inspeção dos arquivos do root isolado encontrou zero ocorrências da
credencial nos 2.064 arquivos da execução; nenhum valor da chave foi impresso.
Uma revisão automática barrou inicialmente o reuso da credencial mantida pela
Athena em outra frente, por falta de autorização específica para o aplicativo.
O proprietário autorizou depois esse reuso para testes da Nara. Essa decisão
posterior não altera o protocolo nem a graduação negativa do v5.
