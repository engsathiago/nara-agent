# Integridade do gate de presença de voz — 04/12/2026

O gate sintético `evals/voice_presence/run_conversation_gate.py` aceitava
`wake` e `transcript` sem exigir que a resposta falada produzisse os estados
`speaking` e `followup`. A alteração verifica os hooks da CLI e os eventos
persistidos no log da mesma missão, com sessão, `request_id`, IDs canônicos e
ordem correspondentes. A documentação de wake word também deixou de anunciar
um modelo “Hey Nara” embutido que o runtime não fornece; openWakeWord exige
um TFLite explícito para a frase escolhida.

Passaram 21 testes focados e as 16 verificações de `scripts/check --staged`.
O gate reforçado passou uma vez de ponta a ponta com Qwen 3.5 4B local:
`listening` → `thinking` → `speaking` → `followup` na mesma sessão e
requisição de fala. O Whisper transcreveu “Nara, diga olá e portuguesse.”;
a resposta foi “Olá! Como posso ajudar você hoje?”. O TTS gerou 41.241
quadros a 16 kHz. Recibo JSON SHA-256:
`54d99e60fdedcfac01270c832a583205fae781e25e3be84253b7cf756eeb3180`.
O áudio de entrada foi gerado e a reprodução interceptada. Nenhum áudio de
microfone foi capturado nem reproduzido no alto-falante. A prova acústica “Ei, Nara”, o
alto-falante, a interrupção real e a repetibilidade em hardware continuam
pendentes.
