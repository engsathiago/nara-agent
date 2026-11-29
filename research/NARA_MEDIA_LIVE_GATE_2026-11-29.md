# Gate local de vídeo e aprendizado — 29/11/2026

A bancada opt-in em `evals/media_live_gate/` exerceu a ingestão da Nara com
um vídeo próprio e sintético de 6,14 s. O arquivo continha narração em
português gerada por `say -v Luciana` e um quadro desenhado localmente com
um endereço de repositório. O original foi arquivado com SHA-256
`922bb151d25e96fc5dd4780544c2c1166655e2816af385de37918cdffa081f3a`.

O `faster-whisper 1.2.1` com modelo `base` em cache local transcreveu a fala
exata. O OCR macOS Vision amostrou 12 quadros e encontrou texto em um. O gate
de extração marcou `local_extraction_gate=true`. Não houve STT remoto. O
recibo de extração está em `evals/media_live_gate/real_extraction_2026_11_29.json`.

O comando `learn-media-study` com `qwen3.5:4b` gerou candidata inativa
`42ca340d9ab5fa19cd15` com recibo SHA-256
`4a181a1419c5cae85530dcd5d8798c73fe856d9c82a27eaabead4e7b8253ff3e`.
A candidata tem erro de redação e não foi promovida. Em dois casos reservados
e sintéticos de verificação de repositório, baseline e candidata obtiveram
1,0 nos dois. O ganho foi zero e `passed=false`. A regra esperada ficou no
oráculo, fora do prompt. Recibos: `real_study_2026_11_29.json` e
`real_transfer_2026_11_29.json` na mesma pasta.

Este resultado comprova extração local e o bloqueio de promoção sem ganho.
Não comprova entendimento de vídeos públicos, verificação de releases
reais, instalação, nem melhora autônoma em tarefa nova. O perfil, o MP4 e os
artefatos extensos da prova ficam em `/private/tmp/nara-media-gate-*` e não
integram o repositório público.
