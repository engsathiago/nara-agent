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
