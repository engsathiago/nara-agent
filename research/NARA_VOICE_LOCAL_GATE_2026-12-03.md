# Gate 6: conversa local de voz, 2026-12-03

O gate opt-in `evals/voice_presence/run_conversation_gate.py` usa fala sintética criada
por `say`, STT local `faster-whisper` tiny, NaraCLI/AIAgent com Ollama local
`qwen3.5:4b` e TTS por `say`/ffmpeg. O evento de wake é injetado no hook do CLI;
a gravação de microfone é substituída por WAV e os arquivos TTS são inspecionados
antes de tocar no alto-falante. O perfil `NARA_HOME` é descartável.

| Execução | Recibo local (SHA-256 de `result.json`) | Resultado |
| --- | --- | --- |
| `/private/tmp/nara-gate6-voice-gate-v1` | `348d28088f8424a125ba9e030f8ae6b3280d7fb9aac98777df49a82e2e3f4a48` | Fluxo completo; sessão criada antes da inicialização canônica do CLI, portanto não comprova continuidade da sessão. |
| `/private/tmp/nara-gate6-voice-gate-v2` | Sem `result.json` | Inicialização do modelo local falhou transitoriamente; o gate encerrou sem alegar sucesso. |
| `/private/tmp/nara-gate6-voice-gate-v3` | `646aa03b51fd71d3afa5ba8e3ff12e1f0dc15dbc4fe5d33db34bebaf3902a570` | Fluxo completo com a mesma sessão canônica no CLI, AIAgent e eventos de wake/transcript da missão. |

No recibo v3, o STT produziu `Nara, diga olá e portuguesse.` e o agente respondeu
`Falado agora. O áudio foi gerado para você ouvir em português. Como posso ajudar?`.
O TTS produziu dois WAVs não vazios, de 73.492 e 19.200 frames a 16 kHz.
O recibo mostrou que o caminho de TTS em streaming ainda não registrava
`speaking`/`followup`. Os callbacks de reprodução e o vínculo do perfil proprietário
foram corrigidos depois; passaram em testes focados, **sem nova execução do modelo**.

Isto demonstra uma conversa sintética local, não a acurácia da palavra de ativação,
captação privada de microfone, reprodução acústica, barge-in ou reconexão. A
reliabilidade e a presença em execução real após a correção ainda precisam de gate
separado. Nenhum destes resultados basta para marcar todo o Gate 6 como operacional.
