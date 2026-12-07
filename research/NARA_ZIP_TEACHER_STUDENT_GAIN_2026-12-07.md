# Primeiro ciclo ZIP completo com professora Cloud e executor local

Em 07/12/2026, a Nara executou um estudo automático no perfil local descartável
`nara-live-zip-study-wx8r6gzc`. A professora foi `gpt-oss:120b-cloud` via Ollama
Cloud; o executor e avaliador dos dois braços foi `qwen3.5:4b` local. O código
estava no commit `e77f7233e11f3d43be3fd610533457f0eb5cc94b`, sem alterações
pendentes. Os digests dos modelos e o protocolo congelado constam no pacote de
evidências abaixo.

O job `study-job-ec85ada481db570e0f747d67` terminou com `worker_exit=0`.
Pesquisou a documentação oficial de `zipfile` em `docs.python.org`, gerou o
currículo, praticou o caso `dev001` (nota 1,0) e avaliou o caso reservado
`trans001`: baseline 0,0; candidata 1,0; ganho médio 1,0; zero regressões.
A admissão nativa da skill passou no caso disjunto `canary001`: baseline 0,0;
skill 1,0. A skill esteve ativa apenas dentro do perfil descartável. O runner
registrou `rolled_back` e confirmou `native_skill_remaining=false` ao sair.
Nenhuma skill foi promovida ao perfil principal do usuário.

Uma tentativa anterior com `glm-5.4:cloud` e o mesmo executor local parou na
geração do currículo com `structured_schema_mismatch`. Não chegou à prática,
transferência ou admissão. Esse fracasso permanece distinto do estudo completo.

O pacote `research/evidence/zip_teacher_student_2026-12-07.zip` arquiva os
recibos, protocolo, candidato, traces e evidências endereçadas por hash. O
arquivo `receipt.json` no pacote contém os resultados compactos e o manifesto
SHA-256 de cada membro. O pacote foi reaberto e seus hashes foram conferidos.

**Limite:** esta é uma observação em uma família ZIP com um caso de prática,
um de transferência e um canário. Não demonstra ganho durável entre sessões,
generalização para outras tarefas ou todos os gates das Fases 2–4. A próxima
entrega incremental pode testar esses pontos no perfil local sem esperar VPS.
