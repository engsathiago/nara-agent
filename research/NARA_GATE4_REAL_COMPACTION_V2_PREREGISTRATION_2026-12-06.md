# Segundo caso reservado de memória arquivada

O primeiro caso `cobalt` recuperou a segunda página e escreveu o arquivo
correto, mas o proxy interrompeu a chamada final ao atingir 47.420 tokens de
entrada reportados. O oráculo inicial não exigia resposta final e marcou
`passed` indevidamente. Esse resultado permanece parcial e não será repetido.

Antes da inferência deste segundo caso, o oráculo foi corrigido para exigir
uma resposta do modelo com `finish_reason=stop`, turno `completed` sem falha,
nenhuma negativa por orçamento, paginação escolhida pelo modelo, bytes exatos,
uma escrita confirmada, busca e escrita no mesmo turno, SHA-256 do recibo,
artefato verificado, missão concluída e projeção consistente. O novo marcador
é `cerulean-archive-delivery-anchor`; o código é gerado aleatoriamente em
novo perfil temporário, sem reutilizar o conteúdo do primeiro caso.

O proxy permite até sete chamadas do agente principal, com ferramentas, e
zero chamadas auxiliares sem ferramentas. Cada resposta fica limitada a 400
tokens de saída; o prazo é 100 segundos. O uso de entrada é informado depois
de cada resposta: o proxy deixa de encaminhar quando alcançar 80 mil tokens
reportados, e a nota exige no máximo 95 mil. Não é reserva pré-envio atômica.
Uma chamada Cloud será feita para este caso, sem repetição após o resultado.

Como no primeiro caso, a compactação usa resumo fixo que omite a resposta,
enquanto o LLM real escolhe busca, paginação, escrita e resposta final. O
runner associa o artefato à missão, portanto este painel não prova essa
associação automática nem qualidade geral de recuperação.
