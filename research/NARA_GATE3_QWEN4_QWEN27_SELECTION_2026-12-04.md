# Seleção local de modelos distintos por categoria — 04/12/2026

## Execução

O protocolo já congelado de duas categorias (`evals/model_comparison/two_category_live.py`)
comparou `qwen3.5:4b` e `orcarouter/Qwen3.8-27B-Uncensored:q4_K_M` em um perfil
`NARA_HOME` descartável. Cada categoria tinha três casos e um avaliador separado.
O servidor Ollama isolado escutou em `127.0.0.1:11435` com
`OLLAMA_MAX_LOADED_MODELS=1` e `OLLAMA_NUM_PARALLEL=1`. O servidor padrão e o
perfil pessoal não foram usados. Os digests, escopos, recibos e quatro chamadas
reais dos agentes filhos estão em
`research/evidence/NARA_GATE3_QWEN4_QWEN27_SELECTION_2026-12-04.json`
(SHA-256 `185630cb32e420b182f15e154f0839b9576e6732f428a84418eee19691071110`).

| Categoria | Qwen 4B | Qwen 27B | Rota dos dois filhos |
| --- | ---: | ---: | --- |
| Manifesto ZIP | 2/3, 2.706 ms | 3/3, 22.729 ms | 27B |
| Total de pedidos aprovados | 2/3, 2.177 ms | 2/3, 13.281 ms | 4B |

Não houve falha de chamada nem divergência de rota. No empate de qualidade do
pedido, o roteador preferiu a menor latência observada; custo externo ficou
desconhecido para ambos. Os quatro filhos `AIAgent` concluíram e fizeram uma
chamada API cada. A checagem independente rejeitou uma rota adulterada. A
primeira versão do verificador da bancada exigia vencedor único por taxa de
acerto e marcou o empate como erro, embora o runtime tivesse aplicado o
desempate por latência. O verificador foi corrigido para comparar taxa, nota,
custo conhecido e latência, mantendo recusa quando não houver desempate.
O JSON preserva o erro original da bancada; o replay offline posterior aprovou
as quatro rotas sem repetir inferências.

Reprodução, com o servidor isolado já iniciado:

```sh
scripts/nara-python -m evals.model_comparison.two_category_live \
  --model qwen3.5:4b \
  --model orcarouter/Qwen3.8-27B-Uncensored:q4_K_M \
  --ollama-url http://127.0.0.1:11435 \
  --output /private/tmp/nara-gate3-new-cohort
```

## Limites

As duas categorias são pequenas e estruturadas. A seleção diferenciada foi
observada, mas não prova ganho de uma equipe completa sobre agente único,
classificação automática de pedidos, custo energético ou qualidade geral dos
modelos. O primeiro ensaio em `11434` foi interrompido quando o serviço Ollama
padrão deixou de responder; seus resultados incompletos não contam. O servidor
isolado carregou o 27B e concluiu a matriz. A bancada ainda precisa de casos
representativos e comparação de orçamento total antes de fechar o Gate 3.
