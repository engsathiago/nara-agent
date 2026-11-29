# Estudo ZIP real em perfil isolado — 29/11/2026

**Resultado: inconclusivo para ganho reservado.** A Nara obteve a documentação
oficial do Python, gerou uma candidata e concluiu a prática, mas o avaliador
reservado excedeu seu limite de 110 segundos antes de atribuir nota. Não houve
promoção de skill nem observação de competência demonstrada.

## Protocolo e isolamento

- A entrada foi uma cópia isolada das três lacunas `native.zip_manifest` criadas
  pela bancada nativa auditada (`qwen3.5:4b`, nota nativa 0/3). O perfil ativo do
  usuário não foi usado.
- O oráculo ZIP existente passou sua calibração. O protocolo manual usou `flat`
  como prática e `nested_unicode` e `multiple_directories` como casos reservados.
  O avaliador executa a Nara real com terminal e compara o `manifest.json` ao
  conteúdo de um ZIP temporário. O limite do job foi 900 s, e o avaliador tem
  um limite interno de 110 s por execução.
- O protocolo não continha `curriculum` nem `skill_admission`, portanto não
  podia publicar uma skill automaticamente.
- A fonte pesquisada foi a [documentação oficial de `zipfile`](https://docs.python.org/3/library/zipfile.html).
  O consumidor atual exige `web_search` e `web_extract` HTTPS; não aceita uma
  cópia local do código ou da documentação como fonte de estudo.

## Recibos observados

| Ciclo | Fonte | Candidata | Prática | Reservado | Ganho | Promoção |
| --- | --- | --- | --- | --- | --- | --- |
| A | Página oficial obtida; extração sem `is_dir` exigido | Não | Não | Não iniciado | Não medido | Não |
| B | Página oficial aceita com `infolist` e `file_size` | Sim | `flat`: 1,0 | Baseline de `nested_unicode`: timeout de 110 s, sem nota; variante candidata não iniciada | Não medido | Não |

No ciclo B, o timeout ocorreu após quatro chamadas reais de `terminal`, com
quatro resultados correspondentes. Há uma candidata gerada e recibo de prática,
mas nenhuma avaliação de transferência foi gravada. O custo permaneceu
desconhecido; 0 no campo estimado não equivale a uso gratuito.

## Limite concreto e próximo gate

O primeiro protocolo era rígido demais para a extração retornada pelo host: ela
continha `infolist` e `file_size`, mas não `is_dir`. O segundo preservou o
avaliador de diretórios e passou pela seleção de fonte, mas o baseline reservado
não terminou dentro do limite interno do oráculo. O ciclo foi encerrado como
falha operacional, sem pontuar o holdout. Para verificar aprendizado, é preciso
obter notas completas de baseline e candidata nos mesmos casos reservados e
aplicar o gate de melhora sem regressões. A falha inicial 0/3 não demonstra que
o procedimento gerado melhorou o modelo.

Os hashes, estados e contagens sem caminhos de perfil estão em
[`nara_zip_study_isolated_2026-11-29.evidence.json`](nara_zip_study_isolated_2026-11-29.evidence.json).
