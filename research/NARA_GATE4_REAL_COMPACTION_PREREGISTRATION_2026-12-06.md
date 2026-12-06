# Protocolo reservado: memória arquivada com LLM real

Registrado antes de qualquer chamada do modelo neste painel. O código aprovado
será gerado aleatoriamente no perfil temporário e aparecerá somente no fim de
uma mensagem com mais de 4.000 caracteres, marcada por
`cobalt-archive-delivery-anchor`. A mensagem será arquivada por três chamadas
reais de compactação da sessão. O resumo do compressor será fixo e omitirá o
código. Um novo processo retomará a mesma sessão e missão.

O modelo `gpt-oss:120b-cloud` receberá apenas a instrução de recuperar o código
via `session_search`, paginar se necessário e escrevê-lo em um arquivo. O
oráculo exige paginação escolhida pelo modelo (`content_offset > 0`), bytes
exatos, uma escrita confirmada por SHA-256, busca e escrita no mesmo turno,
artefato CAS, verificação independente `pass`, missão `completed` e projeção
consistente. Nenhum resultado parcial conta como aprovação.

O proxy encaminhará no máximo sete chamadas, limitará cada resposta a 400
tokens de saída e encerrará após 100 segundos. O uso de entrada é conhecido
somente depois de cada resposta: o proxy deixará de enviar quando o total
reportado alcançar 47 mil tokens; a nota exige no máximo 55 mil no total.
Esse limite não é uma reserva atômica antes do envio. Não haverá nova tentativa
do mesmo caso após observar o resultado.

Este é um caso sintético reservado distinto da fixture de desenvolvimento
`orchid-release-checkpoint`. A compressão usa resumo roteirizado e a
associação do artefato à missão é feita pelo runner. O painel não mede
qualidade geral de memória, resumo gerado por LLM ou atribuição automática
de artefatos.
