# Equipe local real: painel estruturado v3 — 03/12/2026

O ensaio foi executado no commit `ba15d9485f9c40306a2d4a3545fe9e1bdd3b4b90`,
depois de corrigir a chamada da bancada ao binder atual de especialistas.
Usou o `AIAgent` e `delegate_task` reais, o catálogo Legião local,
`qwen3.5:4b` como líder e `llama3.2:3b` como filhos no Ollama local.
Os dois casos concluíram com workers reais e prazo externo de 300 segundos
por caso. O [recibo compacto](evidence/0c6355d70e4049fa03126fd987b871ce76f0a4d870bfeedf9ff5c5621e2decf5.json)
preserva hashes do relatório e das respostas; os perfis e traços integrais
ficaram em `/private/tmp/nara-dynamic-v3-20261203-a`.

| Caso | Direta | Equipe | Tempo direto/equipe | Tokens direto/equipe |
| --- | ---: | ---: | ---: | ---: |
| Cotação e margem | 1,0 | 1,0 | 38,282 / 98,730 s | 2.417 / 7.970 |
| Reposição | 0,0 | 0,0 | 24,481 / 69,964 s | 2.251 / 4.664 |

Na cotação, a rota escolheu `precificacao` para um filho e nenhum especialista
para o outro. Na reposição, não escolheu especialista para nenhum dos dois.
Em ambos os casos a equipe foi mais lenta e usou mais tokens sem melhorar a
nota. Os resultados não autorizam promover delegação automática para esses
modelos e tarefas.

Na reposição, as respostas direta e da equipe continham os valores corretos
(`coverage_days=3`, `shortfall_units=55`, compra de 55 unidades), mas vieram
envoltas em blocos Markdown. O avaliador v3 exige um objeto JSON puro, como
pedido no contrato, e marcou ambas como não analisáveis. Este relatório
mantém a nota original; uma avaliação que aceite Markdown precisará de novo
protocolo e nova execução. O problema prático a resolver é obter saída
estruturada confiável antes de usar a resposta como ação tipada.

Esta é uma observação pequena, não um ganho de qualidade de equipe nem uma
prova de aprendizado. Não mede workers isolados, três modelos distintos,
seleção aprendida entre missões ou custo monetário. O próximo ensaio deve
comparar uma rota que saiba produzir JSON estrito e registrar a decisão de
abstenção quando a delegação não agrega valor.
