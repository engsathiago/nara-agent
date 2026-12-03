# Transferência de memória com LLM local — 03/12/2026

## Protocolo e execução

`evals/nara_memory/llm_transfer_protocol.json` fixa três fatos sintéticos com
códigos novos, uma correção e uma consulta sem resposta. O processo A grava as
memórias com origem `evaluation:fixture:session-a`; novos processos da sessão B
usam `NaraTemporalMemoryProvider.prefetch`. O mesmo `qwen3.5:4b` local recebe
cada pergunta com e sem contexto recuperado, com temperatura zero. O resultado
inclui digest do modelo, hash do protocolo, recibos e IDs recuperados.

Reprodução em perfil descartável:

```sh
scripts/nara-python -m evals.nara_memory.run_llm_transfer \
  --output /private/tmp/nara-gate4-transfer-novo
```

No segundo ensaio, após corrigir o tipo de origem para deixar explícito que
os fatos são sintéticos, a memória obteve **3/3 respostas exatas**, a consulta
sem resposta recebeu `DESCONHECIDO`, e **3/3 respostas positivas** tinham recibo
e procedência da sessão A. Sem memória, o modelo acertou **0/3** códigos. A
correção devolveu `PAPOULA-592`, não a etiqueta antiga `PAPOULA-308`. Evidência:
`research/evidence/NARA_GATE4_LOCAL_LLM_TRANSFER_2026-12-03.json`.

## Limites observados

A pergunta sem resposta recuperou **duas memórias irrelevantes**; o modelo ainda
respondeu `DESCONHECIDO`. O gate de respostas congelado passou, mas a precisão
de recuperação negativa falhou neste caso. Não se deve promover a qualidade de
recuperação ou a Fase 2 inteira com este ensaio.

A bancada chama o provedor real de memória e a API local do Ollama, mas não
atravessa o loop completo de `AIAgent`, gateway ou UI. São quatro perguntas
sintéticas, sem avaliação estatística, variação de modelo, disputa de contexto
ou tarefas reais do usuário. A origem `evaluation` comprova apenas procedência
do fixture, não uma missão independente verificada.
