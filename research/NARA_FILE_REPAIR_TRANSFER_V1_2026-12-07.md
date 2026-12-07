# Transferência real de correção de arquivo v1 — 07/12/2026

O caso e a pontuação foram congelados no commit `98ddc816aa` antes das chamadas
ao modelo. O caso novo exigiu um TSV UTF-8 com tabulações, CRLF e linha vazia
final. A nota pré-registrada era 1 somente se o agente encerrasse com sucesso
e os bytes do arquivo fossem exatamente os esperados. O mesmo
`qwen3.5:4b` local, endpoint, ferramentas `file,terminal`, teto de cinco
chamadas e 120 s foram usados nas duas variantes, em sessões e diretórios
separados do mesmo perfil descartável. `--ignore-rules` excluiu memórias e
skills pré-carregadas; a candidata foi acrescentada ao prompt como texto. O
digest observado do modelo em `/api/tags` foi
`7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`.

| Variante | SHA-256 final | Turno | Nota |
| --- | --- | --- | --- |
| Sem lição | `41cd48ddf3648d53df4db692e780c3c333acd577f19bbfa853a3a89682d79850` | limite de cinco chamadas | 0 |
| Com lição | `16300e9e9be570da76652b14ea2afd786e0dacd52a605ee76d77ccb3567834d8` | limite de cinco chamadas | 0 |

O SHA-256 esperado era
`16300e9e9be570da76652b14ea2afd786e0dacd52a605ee76d77ccb3567834d8`.
A candidata chegou ao artefato correto, mas o runtime marcou o turno como
`max_iterations_reached(5/5)` e saiu com código 1; portanto o delta definido
antes do ensaio é **zero**. A baseline também atingiu o limite, com bytes
incorretos. Os arquivos produzidos, prompts, stdout e stderr foram preservados
em `raw_runs.zip` (SHA-256
`669287e384690c591794e03c704cece9e0ed18472725dfa8ecebee803f062b53`).
O trace de chamadas e o resultado estão em
[`evidence/file_repair_transfer_v1_2026-12-07`](evidence/file_repair_transfer_v1_2026-12-07).
O `result.json` desse diretório tem SHA-256
`076c62fa41b6567e632165a7da625c39d45a24f1414459be7821cfa804ee83c5`.

Este é um ensaio preliminar de aplicação textual da lição no CLI, não uma
avaliação da candidata canônica pelo `LearningLab` ou de uma skill nativa em
missão Kanban. Um caso e uma execução por variante não demonstram ganho
estatístico. A candidata continua inativa; este caso já foi observado e não
será reutilizado como holdout novo. O próximo protocolo precisa reservar
outro conteúdo e permitir um turno de verificação e resposta após o último
uso da ferramenta, sem alterar esta pontuação.
