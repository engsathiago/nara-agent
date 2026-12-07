# Piloto local de estudo automático — 07/12/2026

## Escopo

O gateway instalado no Mac foi executado com o perfil `homologacao`, separado
do estado pessoal. O ciclo automático recebeu um gap observado de manifesto
ZIP, um protocolo fixo com um caso de prática, quatro casos reservados de
transferência e três canários nativos. O instrutor foi
`gpt-oss:120b-cloud` via Ollama; o avaliador local foi `qwen3.5:4b`.

## Recibo observado

- O housekeeping do gateway criou e iniciou automaticamente
  `study-job-722abfccd607c0ab98e0561b`, sem comando manual de execução.
- O ciclo `29d697744452446cb589702169522eb7` concluiu uma geração e nove
  chamadas de avaliação. O caso de prática recebeu nota 1,0.
- Nos quatro casos reservados, baseline e candidato empataram: `export` 1/1,
  `handover` 1/1, `empty-export` 1/1 e `snapshot` 0/0. Delta médio 0,0;
  nenhuma regressão.
- O resultado foi `holdout_failed`; nenhuma skill foi admitida ou ativada.
  O custo foi registrado como desconhecido pelo runtime.
- Recibo do ciclo no perfil de homologação: SHA-256
  `4653a9eaef56776928dd399deb19ccc7f7779fec646d1775d62bf91b759fa4b9`.
  Recibo da transferência: SHA-256
  `0c58e59c074e97915d39e66bf020a9cef44ac25a55585a1e6dd14ec3f06c1ac3`.

## Decisão

O piloto comprovou o gatilho automático, a execução persistente e a rejeição
de uma proposta sem ganho mensurável. Não comprovou aprendizagem útil nem
melhoria de qualidade. O próximo ciclo deve partir de um gap que continue
falhando no baseline reservado atual, ou de um painel que represente casos
reais novos; repetir este mesmo painel sem alterar a hipótese não acrescenta
evidência. A instalação local pode seguir como piloto incremental com
verificações curtas por fluxo alterado, enquanto os gates de promoção e de
entrega completa continuam separados.
