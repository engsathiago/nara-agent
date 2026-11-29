# Retomada IRC após reinício real do gateway — 29/11/2026

O teste `tests/plugins/test_irc_mission_resume.py` agora usa dois processos Python distintos do gateway, com PIDs diferentes e o mesmo `NARA_HOME` descartável. Um peer IRC em loopback aceita um `PRIVMSG` em cada processo e observa a resposta; o primeiro gateway é encerrado e recolhido depois da resposta, antes de iniciar o segundo. O modelo roteirizado local emite `nara_mission_resume` pela ferramenta real nos dois turnos.

A missão criada pela CLI preserva a mesma sessão, o mesmo objetivo e os quatro eventos originais; há exatamente um `mission.goal_bound`. O resultado do segundo turno não duplica a ação confirmada. O runner oficial passou (1 teste, 11,9 s, sem repetição) e os 16 checks oficiais passaram no checkout isolado do ensaio.

A prova é de reinício de processo com transporte IRC e modelo locais, sem conta IRC externa nem eleição de ferramenta por um LLM real. Complementa o ensaio anterior de reconstrução em processo em `research/NARA_IRC_MISSION_GATE_2026-11-29.md`.
