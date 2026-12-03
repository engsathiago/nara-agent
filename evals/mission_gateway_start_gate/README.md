# Chat → missão persistente

`scripts/nara-python -m evals.mission_gateway_start_gate.run --output
/private/tmp/diretorio-novo` atravessa o chat HTTP real com um modelo controlado,
o Tool Search, `nara_mission_start`, Mission Store, goal da sessão, CLI e API do
dashboard em perfil descartável. O diretório de saída deve ser novo.

Com `--ollama-model qwen3.5:4b`, o mesmo pedido explícito usa o modelo local
instalado. O resultado só recebe `passed` se objetivo, critério, quatro eventos,
sessão, goal, CLI e dashboard concordarem. A chamada do modelo não gera o
relatório: este gate prova **início da missão**, não sua execução ou conclusão.
