# Uso de LLM em turno interrompido — 04/12/2026

O painel pareado de equipe registrou seis respostas do Ollama no proxy, mas
zero chamadas no ledger de sessão da Nara. Todas as respostas atingiram o
limite de saída e o runtime tentou continuar o turno. A contabilização ficava
depois desse caminho de recuperação; uma falha posterior podia encerrar o turno
sem registrar a resposta já medida.

`agent/turn_response_check.py` agora chama o contabilizador existente assim
que recebe uma resposta com métricas, antes de tratar truncamento ou recusa.
Ele registra na rota de origem mesmo se a continuação trocar de provider ou
falhar. O recibo de transporte do painel antigo não foi modificado nem
retroativamente importado.

Uma regressão com `AIAgent`, banco SQLite temporário e provider HTTP simulado
reproduziu `0/0/0` (entrada/saída/chamadas) na base. Após a mudança, outra
instância do banco leu `120/32/1` depois de a continuação falhar. Uma sessão
retomada somou apenas o uso novo: `300/43/2`. Resposta sem métricas manteve o
custo desconhecido. Passaram 29 testes focados de recuperação, uso e ledger.

Este teste não fez inferência no Ollama. Uma falha de transporte sem resposta
ou uma resposta sem métricas não permite atribuir tokens nem custo por
estimativa. O painel pareado segue inconclusivo quanto à qualidade da equipe.
