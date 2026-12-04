# Integridade do gate de presença de voz — 04/12/2026

O gate sintético `evals/voice_presence/run_conversation_gate.py` aceitava
`wake` e `transcript` sem exigir que a resposta falada produzisse os estados
`speaking` e `followup`. A alteração verifica os hooks da CLI e os eventos
persistidos no log da mesma missão, com sessão, `request_id`, IDs canônicos e
ordem correspondentes. A documentação de wake word também deixou de anunciar
um modelo “Hey Nara” embutido que o runtime não fornece; openWakeWord exige
um TFLite explícito para a frase escolhida.

Passaram 21 testes focados e as 16 verificações de `scripts/check --staged`.
O gate reforçado ainda não foi executado de ponta a ponta nesta mudança.
Nenhum áudio de microfone foi capturado. A prova acústica “Ei, Nara”, o
alto-falante, a interrupção real e a repetibilidade em hardware continuam
pendentes.
