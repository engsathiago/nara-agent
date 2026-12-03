# Workspace isolado com modelo cloud — 03/12/2026

A Nara passou a aceitar `ollama-cloud-workspace` na rota confiável
`scoped_workspace`. O backend medido pode escolher um especialista/modelo cloud
com perfil `file`, `terminal` ou ambos. A rota exige o endpoint exato de Ollama
Cloud e omite `api_key`. O core lê `OLLAMA_API_KEY` do perfil dono, verifica
o modelo no catálogo antes da admissão durável e entrega a chave apenas pelo
pipe de stdin ao processo temporário. O journal guarda a identidade e o plano,
sem a chave. A execução de ferramentas segue no Docker sem rede e sem mount
de diretórios do host. A versão 1 de terminal permanece local.

O ensaio real partiu do `main` em
`08b7baeab164108917c58077b534512c1bc55906`, com a alteração em árvore.
O worker chamou `glm-5.3-flash:cloud` duas vezes, executou uma chamada da
ferramenta `terminal`, gravou apenas `result.txt` com
`NARA-CLOUD-WORKSPACE-OK\n` (24 bytes), selou o manifesto e confirmou a
remoção do container. O catálogo autenticado respondeu e listou a identidade
base `glm-5.3-flash`. Não houve atestação do modelo servido ou custo monetário.
Nenhum container Nara ficou no daemon. A varredura dos três arquivos do ensaio
não encontrou os bytes da credencial. O
[recibo compacto](evidence/NARA_SCOPED_CLOUD_WORKSPACE_2026-12-03.json)
preserva hashes do resultado e do manifesto em
`/private/tmp/nara-cloud-workspace-direct-20261203-b`.

Uma primeira execução diagnóstica selou o arquivo, mas o broker de teste
escrito para essa chamada direta omitiu `revoke` e impediu a captura do
resultado final. Corrigido o broker, a execução seguinte concluiu; a falha
inicial não foi atribuída ao modelo ou ao executor.

Os testes da rota nativa usam um worker controlado para verificar seleção
cloud, rejeição de chave em rota e host parecido, passagem efêmera da chave,
journal sem chave, entrega e replay sem nova inferência.

Uma execução adicional percorreu líder controlada, `delegate_task`, escolha
de especialista/modelo, worker cloud real, selagem de `spec.json`, commit da
entrega no Mission Control e avaliação independente do conteúdo. O worker fez
três chamadas ao modelo; o avaliador atribuiu 1,0 e a missão registrou uma
nota. Repetir a mesma delegação com a mesma identidade retornou o recibo
original com `new_api_calls=0` e sem nova nota. O perfil local ficou em
`/private/tmp/nara-cloud-workspace-mission-20261203-d`; 39 arquivos foram
examinados sem encontrar a credencial. Nenhum container Nara restou.

O primeiro ensaio nativo encontrou uma validação antiga que recusava qualquer
backend de workspace além do local; a correção foi testada antes da nova
execução. Um ensaio intermediário confirmou a entrega, mas seu replay de teste
perdeu o escopo da credencial; o harness passou a reaplicar o escopo apenas
durante o replay. A execução final passou.

Essa prova cobre uma tarefa real de uma missão, com líder controlada e um
modelo cloud. Não mede seleção por reputação aprendida, handoff cloud entre
três especialistas, desempenho repetível, ganho de equipe ou isolamento dos
workers convencionais fora do modo `scoped_workspace`.
