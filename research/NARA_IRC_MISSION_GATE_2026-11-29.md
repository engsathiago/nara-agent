# Continuidade de missão por IRC local — 29/11/2026

O teste `tests/plugins/test_irc_mission_resume.py` usa o registro e o adaptador IRC de produção, um peer TCP em `127.0.0.1`, GatewayRunner, AIAgent e `nara_mission_resume`. A CLI cria a missão no perfil temporário. Dois ingressos `PRIVMSG` chegam em conexões distintas; o gateway é reconstruído no mesmo processo entre turnos. O servidor de modelo roteirizado em loopback emite a chamada de ferramenta, e o peer observa `PRIVMSG` de resposta. Cada turno contém seu próprio resultado de `nara_mission_resume` para a mesma sessão.

Depois dos dois turnos, a CLI e o SessionDB mostram uma missão `running`, goal preservado, quatro eventos e exatamente um `mission.goal_bound`. O resultado do segundo turno não acrescenta evento duplicado. O runner oficial passou: 1 teste; a repetição no checkout principal também passou.

A prova cobre o caminho local do adaptador e a reconstrução em processo. Não conecta uma conta IRC externa, não reinicia o processo do sistema, não mede escolha espontânea de ferramenta por um LLM real e não comprova todos os mensageiros.
