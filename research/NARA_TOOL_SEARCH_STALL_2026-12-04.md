# Buscas de ferramentas sem progresso — 04/12/2026

Em um perfil descartável, `qwen3.5:4b` chamou `nara_mission_start` e criou a
missão correta pelo gateway na primeira inferência. O primeiro turno seguiu
por 168,05 s: duas chamadas `tool_call` chegaram sem `name`, e depois onze
consultas `tool_search` com textos diferentes não levaram à tarefa. O cartão,
recibo de execução, verificação e artefato permaneceram ausentes. O processo
temporário foi encerrado no limite. Resultado:
`/private/tmp/nara-live-file-mission.Z92jST/result.json`.

O trace persistido mostrou que o modelo produziu os envelopes malformados;
o runtime os recusou corretamente. O Tool Search retornava buscas válidas,
inclusive consultas sem novo nome, e o guardrail antigo só detectava repetição
de argumentos/resultados idênticos. A correção conta descobertas de nomes no
turno, preserva cada resposta, acrescenta orientação após buscas sem avanço e
termina uma rodada composta só de buscas ao atingir o teto configurado.
Descobrir uma ferramenta nova ou executar outra ferramenta com sucesso zera a
contagem. O padrão é cinco stalls; `0` desativa o limite.

A regressão falhou na base e passou no `AIAgent` com respostas roteirizadas.
Passaram 160 testes focados, 16 checks e pre-commit no commit de código.
Ainda não há ensaio live com Qwen depois dessa correção; ela limita custo e
expõe o bloqueio, mas não garante que o modelo escolherá a ferramenta certa.
