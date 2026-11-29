# Nara: medições locais de equipe e ferramenta nativa — 29/11/2026

## Protocolo

Foram usados os runtimes reais da Nara e o endpoint Ollama local. As bancadas são
opt-in, guardam perfis por caso e registram recibos com hashes. Nenhum resultado
promove automaticamente modelo, especialista ou fase. Os recibos resumidos estão
em `research/evidence/`; os traços integrais permanecem em `/private/tmp` na
máquina de ensaio e não são necessários para executar a Nara.

## Equipe dinâmica com Legião

Comando: `scripts/nara-python -m evals.dynamic_team_live.run --live --legiao-root
/Users/fate/Documents/ChatGPT/Diversos/Legiao-Local --output
/private/tmp/nara-team-live-20261129-a`.

- Líder: `qwen3.5:4b`, digest começando em `7f3251fa6878`.
- Filhos: `llama3.2:3b`, digest começando em `a80c4f17acd5`.
- Os dois casos completaram com `delegate_task` real e rota `nara-measured`.
- Oferta/margem: direto e equipe fizeram 2/3 pontos. Direto: 16,193 s e
  2.092 tokens; equipe: 143,238 s e 7.258 tokens.
- Reposição: direto e equipe fizeram 2/3 pontos. Direto: 16,642 s e
  2.131 tokens; equipe: 39,226 s e 5.754 tokens.
- Na tarefa de reposição, a busca do Legião escolheu `campanha_trafego` para
  uma subtarefa de estoque. Isso não é uma seleção adequada e exige correção
  do resolver e nova medição.
- A nota textual falhou em respostas que omitiram o preço, omitiram a chave
  solicitada ou responderam em inglês onde se exigia recomendação em português.

**Conclusão:** a rota de equipe funciona, mas estes casos não mostram ganho de
qualidade ou tempo; a Fase 5 continua sem promoção operacional. A bancada ganhou
um prazo externo de 300 s por caso após este ensaio para limitar execuções futuras.

## Tarefa nativa de terminal

Comando: `scripts/nara-python -m evals.native_agent_model_benchmark.run --model
qwen3.5:4b --repeats 1 --case-timeout 180 --output
/private/tmp/nara-native-model-20261129-b`.

- Três ZIPs congelados foram avaliados: plano, Unicode aninhado e múltiplas
  pastas. Todos tiveram traço completo de chamadas reais ao terminal e foram
  pontuados, sem timeout.
- O modelo recebeu 0/3 acertos, com 3, 5 e 6 chamadas ao terminal e 47,243 s,
  51,403 s e 54,118 s, respectivamente. No primeiro caso ele inspecionou o ZIP,
  mas não gravou `manifest.json`; no fim afirmou que `source.zip` não existia,
  apesar de o arquivo estar presente no diretório do caso.
- Uma tentativa anterior (`/private/tmp/nara-native-model-20261129-a`) ficou
  sem nota porque o worker perdeu o `PYTHONPATH` do ambiente Nara e o gateway
  não importou `ruamel`. A bancada agora preserva esse caminho e o ensaio
  seguinte produziu três notas válidas.

**Conclusão:** `qwen3.5:4b` nesta configuração não demonstrou capacidade
confiável de concluir a tarefa ZIP. A bancada não classifica modelos em geral;
outra amostra e outros modelos devem ser medidos antes de escolher uma rota.

## Repetições e ajuste do resolver

A primeira correção do resolver removeu combinações por substring e palavras
incidentais. A repetição `/private/tmp/nara-team-live-20261129-b` não escolheu
mais o especialista de tráfego para estoque, mas também não escolheu o
especialista de precificação numa consulta longa. O segundo ajuste pontuou um
termo distintivo exato no nome e manteve a margem entre candidatos.

No catálogo real desta máquina, sem LLM, o pedido longo de margem agora escolhe
`precificacao` (score 0,5), enquanto `negociacao` fica em 0,303846; estoque
permanece com a líder, e um pedido de campanha escolhe `campanha_trafego`.

A medição final `/private/tmp/nara-team-live-20261129-c` confirmou a seleção
`precificacao` no caso de margem e abstenção no caso de estoque. Porém, a
qualidade não melhorou de forma consistente:

- Margem: direto 2/3, equipe 0/3; 16,898 s versus 154,3 s; 2.127 versus
  9.391 tokens.
- Reposição: direto 0/3, equipe 1/3; 17,125 s versus 31,854 s; 2.194 versus
  4.079 tokens.

O recibo resumido está em `research/evidence/NARA_DYNAMIC_TEAM_POST_ROUTING_2026-11-29.json`.
Estes dois casos e uma execução por caso não provam benefício líquido nem
justificam delegação automática para essa combinação de modelos/prompts.

## Modelo local de 27B

`qwen38-unc-64k:latest` foi medido na mesma bancada ZIP em
`/private/tmp/nara-native-model-27b-20261129-a`. Seu runner ocupou cerca de
21 GB e dividiu CPU/GPU neste Mac. Os três casos excederam os 110 segundos do
oráculo interno antes de qualquer chamada ao terminal e ficaram **sem nota**.
O limite externo de 240 segundos por caso não altera o prazo interno do oráculo.
O recibo está em `research/evidence/NARA_NATIVE_MODEL_27B_2026-11-29.json`.
Isso mede inviabilidade prática desta configuração e prazo neste hardware;
não é uma nota zero de qualidade do modelo.
