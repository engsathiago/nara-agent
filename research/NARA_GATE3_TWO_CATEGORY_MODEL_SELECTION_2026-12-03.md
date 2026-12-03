# Medição local de duas categorias e seleção real de worker — 03/12/2026

## Protocolo

`evals/model_comparison/two_category_live.py` cria um único perfil descartável,
congela duas categorias antes da inferência e usa o CLI `nara mission
model-benchmark-*` com avaliação em processo separado. As rotas são os modelos
Ollama instalados `qwen3.5:4b` e `llama3.2:3b`, com digests registrados no
resumo. Cada categoria tem três casos e o mesmo teto de 768 tokens. A primeira
é previsão de manifesto ZIP; a segunda filtra linhas aprovadas e calcula o
total em centavos com um novo avaliador estrito. São tarefas estruturadas,
distintas da capacidade de usar o terminal ou de delegar trabalho aberto.

Após as duas matrizes, o mesmo perfil configura `nara-measured` e chama
`delegate_task` quatro vezes. O runtime cria filhos `AIAgent` reais que usam
Ollama local; cada categoria é repetida uma vez. Uma auditoria independente do
resultado exige dois filhos concluídos por categoria, ao menos uma chamada API
por filho, o modelo com maior taxa de acerto no cohort e o hash do cohort no
rótulo da rota. Um controle com modelo adulterado foi rejeitado.

Reprodução, sem download de pesos:

```sh
scripts/nara-python -m evals.model_comparison.two_category_live \
  --model qwen3.5:4b --model llama3.2:3b \
  --output /private/tmp/nara-model-gate-novo
```

## Resultado observado

Duas execuções independentes do protocolo passaram. A segunda, reproduzida em
`research/evidence/NARA_GATE3_TWO_CATEGORY_MODEL_SELECTION_2026-12-03.json`,
obteve:

| Categoria | Qwen 4B | Llama 3B | Latência média Qwen / Llama |
| --- | ---: | ---: | ---: |
| Manifesto ZIP | 2/3 | 1/3 | 1,886 / 4,047 ms |
| Total de pedidos aprovados | 2/3 | 1/3 | 2,237 / 17,913 ms |

Não houve falha de chamada ou divergência de rota. O custo de chamada ficou
`null` para os dois modelos: Ollama local não forneceu preço, e custo de energia
não foi medido. A primeira execução também marcou Qwen 2/3 e Llama 1/3 em cada
categoria; na aritmética, a latência Llama foi 2,205 ms. A diferença grande
entre as duas latências Llama mostra que este Mac compartilhado não sustenta
ranking estável de velocidade com uma amostra tão pequena.

Em ambas as categorias, o roteador escolheu Qwen 4B com a base explícita
`66.7% verified` e o cohort da categoria. Quatro filhos terminaram, cada um
com uma chamada API; a repetição manteve o mesmo modelo e o mesmo cohort.
Na segunda execução, os quatro responderam `ACK`. Isso prova a aplicação e
repetição da escolha medida no filho real, não qualidade geral do filho.

Os protocolos têm SHA-256 `c9debef0eaf8bc0e8c9e2864ab47290e2b8115e7e2eeb1eb82198adf54be1f99`
(ZIP) e `1c63dfaedae4ceda143a305e113665bcc09e586ced7a902ffcd97ed4764f12e7`
(pedido). O JSON de evidência tem SHA-256
`359ecf58ba1f64dbc8b26e66ad6d5eaa0f890b810bb7e6e01ace7efd7b07c4ce`.
O perfil completo e os recibos por caso estão em
`/private/tmp/nara-gate3-two-category-20261203-b` nesta máquina. A validação
de rota foi acrescentada ao harness após a inferência e executada offline sobre
os resultados de ambas as execuções; não alterou prompts, respostas ou notas.

## Limites

As categorias foram declaradas antes das chamadas, mas são pequenas e
sintéticas. O mesmo modelo ganhou as duas; o ensaio não demonstra seleção de
modelos **diferentes** por tarefa nem superioridade geral de Qwen. A categoria
precisa ser informada pelo chamador; classificação automática não foi testada.
Não houve comparação de ferramentas, três especialistas, orçamento conjunto ou
ganho da missão sobre execução direta. A escolha deve permanecer limitada a
estas evidências até ensaios representativos com oráculos independentes.
