# Currículo ZIP com modelo local 27B e orçamento congelado — 29/11/2026

## Contrato

A comparação usou uma requisição **inicial** v4 arquivada no estudo ZIP real,
com fonte pública selecionada antes da geração. O SHA-256 dos bytes da requisição
foi `b0d3e93014d033fde1dbd69df965f3e7a7150fd7833df5386ff2e6c8fa2f2ef9`.
O harness reconstruiu o contrato atual de geração e congelou os validadores
de produção no avaliador independente. O modelo solicitado foi
`qwen38-unc-16k:latest`, digest instalado
`3cd491879d8edb7e1a88e1f9fd23df2bc821c9424bf1590346606a3b9dc7db32`.
Ambas as sondas usaram o mesmo limite de 300 s por chamada e um perfil
temporário separado. O benchmark registra teto de saída e timeout no escopo;
esses escopos não são combinados para selecionar o modelo.

| Teto de saída | Perfil temporário | Resultado | Duração | Nota |
| --- | --- | --- | --- | --- |
| 8.192 tokens | `nara-live-model-comparison-sb0ag0b1` | `APITimeoutError` | 301,191 ms | sem nota |
| 1.536 tokens | `nara-live-model-comparison-kwj9fgux` | geração; erro do avaliador antes da nota | 203,442 ms | 0 no regrade offline |

No primeiro ensaio, o benchmark completou seu próprio registro com uma linha
`call_failed`, zero respostas graduadas e zero trocas de rota. O escopo foi
`1f3fcb27a84724d9d5f27ba39918d02d2c633f53abcf54`. O tempo maior não
converte timeout em erro de conteúdo: não houve resposta para o validador.

Na segunda sonda, o modelo respondeu com 553 tokens de saída para um teto de
1.536, portanto não há evidência de truncamento por esse teto. O benchmark
arquivou a geração, mas falhou em seguida porque passava o timeout de 300 s ao
`ProcessEvaluator`, que aceita no máximo 120 s. O teste de contrato reproduziu
esse erro antes da correção e passou depois que o tempo do avaliador foi
limitado separadamente a 120 s. A missão da sonda permaneceu `failed` e não foi
retroativamente declarada concluída.

Os bytes arquivados da resposta foram conferidos pelo SHA-256 e avaliados uma
vez, **sem nova inferência**, usando o mesmo grader congelado, fora da missão
falha. A nota foi 0: a proposta incluiu a pergunta `is_dir` citando `s0041`,
mas nenhum trecho fornecido contém `is_dir`. Ela deveria omitir essa pergunta
na fonte disponível. Esse é um erro didático de suporte à citação, não uma
falha do tamanho máximo de resposta. O grader rejeitou a candidata antes de
qualquer prática ou transferência. A Evidence compacta está em
`research/evidence/NARA_CURRICULUM_27B_BUDGET_GATE_2026-11-29.json`.

## Alteração da bancada

`--request-timeout` permite congelar de 1 a 600 s por chamada. O deadline total
cobre a matriz rota × caso, limitado a 3600 s, e o processo supervisor acompanha
esse deadline. O padrão continua 120 s. O escopo do benchmark inclui o timeout,
mantendo comparações com orçamentos diferentes separadas. Não houve mudança na
nota mínima, no oráculo ZIP, na independência dos casos ou no gate de promoção.
O avaliador mantém seu próprio limite de 120 s, mesmo quando o modelo recebe
um orçamento maior.

Um teste do caminho de geração + grader falhou antes da correção e passou
depois. Os testes oficiais de modelo e currículo passaram (15/15) após a
correção, e `scripts/check --staged` concluiu 16 checks. O teste real usa apenas a fonte arquivada,
Ollama local e perfis descartáveis; nenhum procedimento ou skill foi ativado.

Na integração, o CI apontou um teste legado que ainda rejeitava timeout de
121 s. A expectativa foi atualizada para rejeitar 601 s, mantendo a prova de
limite inválido. A repetição incluiu recuperação do benchmark: quatro arquivos,
28 testes aprovados no macOS.
