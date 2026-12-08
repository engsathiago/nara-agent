# Snapshot de contexto Kanban no Nara Office

O gateway monta e persiste a política privada de cada run Kanban antes da
admissão. O hook `kanban_run_admit` agora envia um comprovante com SHA-256 e
tamanho em bytes dessa política exata. O Mission Store grava o comprovante no
evento `mission.run_admitted`; replay com a mesma identidade e outro hash é
recusado. O texto, caminhos, habilidades e demais campos privados da política
não são enviados à projeção do Office.

O detalhe do worker mostra o comprovante somente quando o lease, a tarefa, o
run, o perfil e a sessão do gateway têm proveniência inequívoca no Kanban.
Runs anteriores ao novo campo continuam mostrando o registro como
indisponível. A impressão digital comprova quais bytes foram congelados para
o run; não prova que o modelo leu cada campo, nem equivale ao prompt completo
da sessão.

Testes focados cobrem a origem da impressão digital no gateway, persistência
e replay no Mission Store, atribuição de sessão, resposta autenticada da API
e apresentação no Desktop. Um ensaio vertical executa um worker Kanban real
e confere o comprovante no evento de admissão. Instalação e uso online ficam
para a etapa de desenvolvimento combinada.
