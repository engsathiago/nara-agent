# Ensaios locais de voz e currículo — 29/11/2026

## Palavra de ativação

O utilitário reproduzível `evals/voice_presence/synthetic_asr.py` sintetizou seis frases por voz com duas vozes pt-BR instaladas no macOS, converteu os arquivos para PCM16 e os passou ao snapshot local de faster-whisper Small em CPU, offline. A transcrição começou com “Ei, Nara” em 1/4 falas positivas e 0/8 controles negativos. As duas gravações da frase isolada falharam. Uma repetição independente no checkout principal com o mesmo snapshot e as mesmas vozes reproduziu todas as 12 transcrições e as mesmas contagens. Recibo por frase: `research/evidence/NARA_SYNTHETIC_ASR_PTBR_2026-11-29.json`.

Esse resultado é de ASR em arquivos completos e vozes sintéticas. Não mede microfone, pessoas reais, ruído, streaming, latência de wake word nem o detector acústico próprio. O baseline não cumpre o gate de promoção.

## Currículo ZIP

Uma versão experimental do enunciado tentou tornar explícitos diretório e arquivo aninhado, sem fornecer entradas reservadas ou saídas esperadas. Tanto o enunciado original quanto o experimental tiveram 1/1 no comparador isolado com o mesmo modelo local. No estudo completo descartável, o enunciado experimental produziu três propostas com topologia repetida entre desenvolvimento, transferência e canário, rejeitadas pelo validador congelado. O ajuste foi descartado e nenhum código de produção ou skill foi promovido. Recibo: `research/evidence/NARA_ZIP_BRIEF_V4_NO_GAIN_2026-11-29.json`.
