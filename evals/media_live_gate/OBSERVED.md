# Ensaio local de vídeo PT-BR — 29/11/2026

- Origem sintética: texto desenhado com Pillow em PNG local, fala produzida
  por `say -v Luciana` e multiplexação com FFmpeg em MP4 de 6,14 s.
- Nara arquivou o original com SHA-256
  `922bb151d25e96fc5dd4780544c2c1166655e2816af385de37918cdffa081f3a`.
- STT local: `faster-whisper 1.2.1`, modelo `base` em cache, transcrição PT-BR
  exata e timing disponível. O teste não usou API STT remota.
- OCR: macOS Vision analisou 12 quadros e arquivou 1 quadro com texto; leu
  `NARA VIDEO TESTE` e `github.com/ggml-org/whisper.cpp`.
- `local_extraction_gate=true`; este valor prova apenas extração e procedência.
- Estudo: `qwen3.5:4b` retornou candidata inativa `42ca340d9ab5fa19cd15`,
  recibo SHA-256
  `4a181a1419c5cae85530dcd5d8798c73fe856d9c82a27eaabead4e7b8253ff3e`.
  A redação tem um erro (“Abaia”), e o nome do repositório visto no quadro
  ainda não foi verificado na API oficial neste ensaio.
- Transferência reservada executada depois do estudo, em dois instantâneos
  sintéticos de repositórios diferentes do vídeo. O prompt não continha a
  regra esperada. Baseline e candidata acertaram 1,0 nos dois casos; ganho
  médio 0, `passed=false`. Não há evidência de aprendizado transferido.
- `promotion_ready=false`, `skill_activated=false`; nenhuma promoção ocorreu.

Os recibos resumidos estão nos JSONs adjacentes. O perfil e os originais de
ensaio permanecem em `/private/tmp/nara-media-gate-*` nesta máquina; são
artefatos descartáveis e não fazem parte da entrega pública.
