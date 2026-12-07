# Piloto local de voz — 07/12/2026

Este ensaio usa a instalação local em `~/.nara` e áudio sintético gerado no Mac.
O backup da configuração anterior está em
`~/.nara/config.yaml.before-voice-pilot-2026-12-07`. O detector contínuo continua
desativado; não houve gravação pelo microfone nem conversa humana ao vivo.

- STT local `faster-whisper small`, idioma `pt`: transcreveu o WAV PCM16/16 kHz
  de `say -v Luciana` como “Ei, Nara, pode me dizer que horas são?”. O modelo
  `base` confundiu “horas são” com “oração” na mesma amostra.
- TTS Edge `pt-BR-FranciscaNeural`: gerou um MP3 de 3,936 s / 23.616 bytes;
  o STT local transcreveu a saída como “Olá, sou a Nara. Podemos continuar a
  missão.” Isso comprova os adaptadores STT e TTS nessa máquina e configuração,
  não a qualidade de uma conversa contínua.
- O vocabulário BPE do modelo Sherpa instalado rejeitou a vírgula da frase
  padrão `Ei, Nara`: `text2token(["EI, NARA"])` retornou lista vazia.
  A preparação do keyword agora envia `EI NARA` e falha explicitamente se o
  modelo não produzir tokens. O teste de contrato passou.
- Um replay do mesmo WAV de 3,017 s no motor Sherpa real, em quadros PCM16
  de 80 ms, com silêncio final, produziu **zero detecções** mesmo após a
  correção da tokenização. Esse modelo GigaSpeech ainda não pode ser promovido
  como detector “Ei, Nara” em português.

**Operação do piloto:** manter wake word desligado e usar voz sob acionamento
explícito na CLI/Desktop. A aprovação do detector contínuo ainda depende do
corpus humano PT-BR e dos limiares da seção 22 do datasheet. O fluxo sintético
STT → agente → TTS na mesma missão foi testado separadamente em
`NARA_VOICE_LOCAL_GATE_2026-12-03.md`.
