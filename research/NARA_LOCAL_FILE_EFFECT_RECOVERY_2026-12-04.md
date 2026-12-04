# Reconciliação de escrita local após queda — 04/12/2026

`pre_tool_call` persiste no Receipt Store o caminho host resolvido e o SHA-256
do conteúdo pretendido antes de `write_file` executar. O supervisor, ao abrir
uma missão de uma execução anterior, consulta o arquivo com leitura sem seguir
symlink. Quando o arquivo regular está estável durante a leitura e os bytes
correspondem ao hash preparado, assenta o recibo como `confirmed` com método e
referência da observação. Não reexecuta a ferramenta. Arquivo ausente,
modificado ou inacessível mantém o recibo pendente e a missão em `needs_input`.

O teste `tests/plugins/mission_control/test_file_effect_recovery.py` prepara a
intenção pelo hook real, simula a perda do retorno após o efeito, reabre o
Mission Store e verifica reconciliação idempotente, projeção íntegra e nenhuma
reescrita. O caso divergente verifica o bloqueio conservador. O teste não mata
um processo real; a fixture de `SIGKILL` do Gate 1 e o browser pós-queda
cobrem separadamente a fronteira entre processos.

Essa observação requer host local com `O_NOFOLLOW` e comprova o estado final do
arquivo no instante da leitura. Ela
não prova a autoria da escrita, nem retoma o turno do LLM interrompido. Arquivos
em SSH/container, patches, comandos de terminal, browser e controle do desktop
precisam de observadores próprios; sem prova, permanecem `unknown` ou `pending`.
