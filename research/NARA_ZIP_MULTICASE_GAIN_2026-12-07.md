# Transferência ZIP em quatro casos reservados e três canários

Em 07/12/2026, o runner `evals/generated_curriculum/run_zip_study.py` executou
`--model gpt-oss:120b-cloud --evaluation-model qwen3.5:4b
--fixed-panel-native-canary` no perfil descartável
`nara-live-zip-study-evfhmqci`. O checkout estava no commit
`dbb47bd97fd978e4c3c1a3d1a3d0c641b3e987a7`. A professora Cloud gerou a
candidata; o Qwen 4B local executou os dois braços com o mesmo protocolo. Os
digests e hashes das fontes, avaliadores e modelo nativo estão no pacote de
evidências.

O job `study-job-877f8b215b7fd048faeb417c` terminou `completed`, com
`worker_exit=0`. A prática `development` marcou 1,0. A transferência
reservada passou, com ganho médio 0,75 e zero regressões:

| Caso | Baseline | Candidata |
| --- | ---: | ---: |
| `export` | 0 | 1 |
| `handover` | 1 | 1 |
| `empty-export` | 0 | 1 |
| `snapshot` | 0 | 1 |

A admissão nativa avaliou três casos disjuntos e passou, com ganho médio 2/3
e zero regressões:

| Canário | Baseline | Skill |
| --- | ---: | ---: |
| `canary-ledger` | 0 | 1 |
| `canary-journal` | 0 | 1 |
| `canary-directories` | 1 | 1 |

Este painel tinha `evaluation_only=true`. Portanto, a skill foi **avaliada**,
mas não ativada; `activated_in_temporary_profile=false` e
`native_skill_remaining=false`. O perfil principal do usuário não foi
alterado. O pacote
`research/evidence/zip_multicase_teacher_student_2026-12-07.zip` contém
protocolo, entradas, resultados, traces e evidência por hash. Seu
`receipt.json` lista o SHA-256 de cada membro; todos foram conferidos após
reabrir o pacote. Não foram encontradas credenciais pelos padrões de varredura
antes do arquivamento.

**Limite:** o painel v1 já existia no repositório e avalia apenas uma família
de ZIP. Esta é uma única repetição, com um caso de desenvolvimento, quatro
casos de transferência e três canários. A prova fortalece o ganho observado
no estudo menor, mas não demonstra ganho longitudinal em missões diferentes,
generalização para outras famílias ou qualidade estatística suficiente para
ativação por padrão. Esses gates continuam abertos para o piloto local.
