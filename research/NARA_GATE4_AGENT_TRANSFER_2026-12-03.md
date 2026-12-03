# Gate 4: transferência de memória pelo agente completo

O teste anterior em `research/NARA_GATE4_LOCAL_LLM_TRANSFER_2026-12-03.md` media o provedor diretamente. Este gate executa `NaraCLI.chat`, o gateway e o `AIAgent` em dois processos/sessões separados, com o Ollama local `qwen3.5:4b`.

Um processo criou uma missão sintética, anexou um artefato e obteve verificação independente `pass` antes de concluir a missão e registrar o fato em `nara_temporal` com origem `verified_mission`. Um segundo processo abriu uma sessão nova com o mesmo perfil e perguntou pelo código de revisão. Uma terceira execução usou um perfil descartável vazio com a mesma configuração e pergunta.

| Condição | Resposta | Memória entregue à API | Receipt |
| --- | --- | --- | --- |
| Perfil com missão verificada | `AZUL-617` | Sim | `af9dbd7a567b4b40ba38349569497b6e` |
| Perfil vazio | `DESCONHECIDO` | Não | Nenhum |

O receipt da segunda sessão aponta para o ID da memória da primeira, cuja origem persistida é `verified_mission:mission:agent-memory-transfer-seed`. O conteúdo e o receipt aparecem na mensagem de usuário enviada à API. Os IDs das sessões de gravação e leitura são distintos. O resultado detalhado e o digest do modelo estão em `research/evidence/NARA_GATE4_AGENT_TRANSFER_2026-12-03.json`.

O primeiro ensaio diagnóstico usou `ignore_rules=True` no harness. Em `gateway/session_execution.py`, essa opção ativa `skip_memory`, por isso não houve prefetch nem receipt. Esse ensaio foi descartado; o harness foi corrigido e cada condição controlada foi executada uma vez. Não foi identificado defeito de integração no produto.

Reprodução com Ollama local já disponível:

```bash
scripts/nara-python -m evals.nara_memory.run_agent_transfer --output "$TMPDIR/nara-agent-transfer-fresh"
```

O destino precisa ser novo e fora do checkout. O script cria dois perfis descartáveis e salva `result.json`. O gate cobre um fato e uma pergunta por condição; não mede qualidade geral de recuperação, múltiplos usuários, modelos em nuvem ou confiabilidade estatística.
