# Ensaio registrado antes da inferência: fallback de modelo em missão

O perfil descartável terá uma missão e uma task ligadas antes do turno. O
modelo primário `failed-primary` receberá HTTP 401 em um servidor loopback
real. A rota secundária `gpt-oss:120b-cloud` será chamada pela API OpenAI
compatível do Ollama local, via proxy loopback medidor. O pedido é escrever
exatamente `Nara provider fallback completed.\n` em `delivery.txt`, ler o
arquivo e concluir o turno. A avaliação confere: uma requisição de chat no
primário, evento `llm.route.changed` com motivo `auth` e IDs de tarefa/turno,
somente respostas do modelo secundário, conclusão do turno, bytes exatos, um
recibo de escrita confirmado, leitura confirmada, artefato CAS com verificação
independente e missão `completed` com projeção íntegra.

Limites da única execução: até cinco chamadas de geração secundárias, 320
tokens de saída por chamada, 70 s, no máximo 60.000 tokens de entrada
reportados; o proxy para novas chamadas ao alcançar 50.000 reportados. A
contagem de entrada é pós-resposta, não reserva atômica pré-envio. Falha ou
limite produz resultado negativo sem reexecutar automaticamente.

O teste mede esta combinação de duas rotas e um arquivo simples. Não prova
ranking de provedores, retomada após queda, seleção automática da melhor
rota, nem qualidade estatística. A credencial Cloud fica no serviço Ollama
local; o script não lê nem registra seu valor.
