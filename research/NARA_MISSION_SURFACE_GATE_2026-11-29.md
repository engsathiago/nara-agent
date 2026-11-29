# Missão compartilhada entre CLI e dashboard — 29/11/2026

A prova em evals/mission_surface_gate criou uma missão real pelo comando
Nara mission create em um perfil descartável. O dashboard HTTP autenticado
leu a missão em estado draft. Uma requisição sem token recebeu HTTP 401.
Depois que a CLI mudou a missão para planned, um segundo processo HTTP
reabriu o mesmo perfil e projetou a missão atualizada. O comando CLI
mission show --events e a API HTTP retornaram os mesmos dois eventos, na
mesma ordem, sem criar outra missão.

O resultado público em
research/evidence/NARA_MISSION_SURFACE_GATE_2026-11-29.json registra
um evento antes, dois depois, duas instâncias HTTP, nenhuma missão
duplicada e SHA-256 dos eventos. O teste vertical oficial passou.

O host de prova usa o app FastAPI real e o token de sessão real do dashboard.
Ele não executa a inicialização completa de Nara serve, o cliente Electron
Desktop nem um adapter de mensagens. Portanto a prova cobre a projeção
compartilhada entre CLI e API do dashboard, mas não satisfaz sozinha o
contrato completo de iniciar no CLI, observar no Desktop e continuar pelo
gateway. Não houve chamada a modelo nem ação externa.
