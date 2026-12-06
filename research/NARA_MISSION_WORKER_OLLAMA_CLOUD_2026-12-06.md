# Missão chat → Kanban → worker com Ollama Cloud

Em 06/12, um ensaio isolado da Nara concluiu uma missão de arquivo com
`gpt-oss:120b-cloud`. O chat criou a missão e vinculou o cartão; o dispatcher
iniciou o worker real. O worker concluiu o cartão, registrou uma única escrita
confirmada e o `chat-file-verifier` aprovou o arquivo por SHA-256. A missão
terminou `completed`, com saída do worker igual a zero. O percurso levou 12,4 s.

O proxy de ensaio encaminhou seis chamadas HTTP 200: duas do chat e quatro do
worker, incluindo o `goal_judge` real da entrega. O Ollama informou 41.488
tokens de entrada e 571 de saída. Havia teto de 400 tokens de saída por
chamada, 100 s, duas chamadas de chat e até cinco de worker. A entrada foi
medida após cada resposta; o corte preventivo de 50 mil tokens informados
protegia o teto de 60 mil, mas não era uma reserva pré-envio atômica.

O viewer assumiu explicitamente o controle da automação do chat, suspendendo
seu julgamento automático para manter as duas chamadas de criação dentro do
orçamento. O julgamento da entrega pelo worker permaneceu ativo. Nenhum
veredito foi simulado. Assim, este ensaio comprova o percurso com LLM real,
artefato e verificação; não mede continuação autônoma do chat, recuperação de
queda nesse mesmo modelo, outras ferramentas nem comportamento repetido.

O [recibo compacto](evidence/mission_worker_gate/ollama_cloud_2026-12-06.json)
registra IDs, estados, SHA-256, chamadas, uso e limites. O teste de recuperação
após queda de escrita está descrito separadamente em
`evals/mission_worker_gate/README.md` e usa modelo determinístico.
