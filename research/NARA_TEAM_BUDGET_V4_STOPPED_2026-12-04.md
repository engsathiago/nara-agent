# Comparação da Nara sob teto compartilhado, interrompida no segundo par

A Nara direta e a equipe com dois filhos ficaram sem resposta avaliável
nos dois primeiros pares. A execução foi interrompida após o segundo par
por futilidade operacional. Quatro pares reservados ficaram sem inferência.
O resultado deixa em aberto o ganho de qualidade e a decisão de delegar.

O ensaio local usou Qwen 3.5 4B no Ollama 0.40.5. Cada braço teve o mesmo
teto agregado de 288 tokens de saída, 8.192 tokens somados para a aceitação
e 40 segundos de prazo. A ordem alternou direta–equipe e equipe–direta.
O limite agregado de entrada e saída dependia da medição posterior do Ollama.
O protocolo, painel e oráculo ficaram congelados durante o ensaio.

| Caso | Braço | Tempo (s) | Entrada observada | Saída observada |
| --- | --- | ---: | ---: | ---: |
| Vagas da oficina | Direta | 28,418 | 1.526 | 288 |
| Vagas da oficina | Equipe | 33,250 | 3.323 | 224 |
| Liberação de documentos | Equipe | 31,043 | 3.347 | 224 |
| Liberação de documentos | Direta | 30,507 | 1.533 | 288 |

As seis chamadas ao Ollama consumiram todo o teto que lhes foi reservado.
Cada direta esgotou 288 tokens na primeira chamada. Os filhos esgotaram
160 e 64 tokens em cada equipe, respectivamente por ordem de chegada ao
proxy. A Nara tentou chamadas de recuperação, rejeitadas pelo limite
pré-definido de chamadas de cada papel. A líder da equipe não chegou à
síntese. Nenhum braço atingiu o prazo de 40 segundos. O proxy enviou
`think=false`; os recibos preservados não mostram a divisão entre
raciocínio e texto de saída, portanto o efeito desse parâmetro fica em aberto.

O ledger de sessão da Nara registrou zero chamadas nos quatro braços,
enquanto os recibos de transporte registraram seis chamadas ao Ollama.
A tabela usa os recibos do transporte. O ensaio não mediu custo monetário
nem energia. A interrupção ocorreu depois dos dois primeiros pares e o
processo do próximo braço chegou a preparar seu perfil, mas encontrou o
proxy fechado antes da primeira chamada.

[Prerregistro](NARA_TEAM_BUDGET_V4_PREREGISTRATION_2026-12-04.md) ·
[Recibo compacto](evidence/team_live/20bd56aec535914c6f38005e995327b23f2cd701898b24a399472cf9f2c12a72.json)
