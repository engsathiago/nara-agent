# Lição inativa de uma correção real de arquivo — 07/12/2026

O consolidador anterior descartava todos os recibos genéricos `execute tool ...`
do runtime. Uma missão real que escrevia bytes incorretos, recebia a recusa de
`kanban_complete`, corrigia com `write_file` e terminava com verificação
independente não gerava candidata de procedimento. A nova asserção no teste
vertical falhou nessa base: `created` estava vazio.

O Learning Lab agora reconhece apenas a sequência observada de escrita local
com SHA-256 incorreto, escrita posterior com o digest exigido e verificação
`pass` pelo `chat-file-verifier`, associada ao mesmo executor e critério. A
missão deve estar `completed` e o cartão `done`. A candidata contém passos
gerais para preservar os bytes, comparar o SHA-256 e corrigir antes do handoff;
não copia o caminho, conteúdo ou digest da tarefa original. O artefato de
verificação permanece vinculado à candidata.

O teste chat → missão → Kanban → worker de processo real → duas escritas →
verificação → consolidação passou depois da mudança. A memória procedural e
o arquivo da candidata ficam com status `candidate`; não entram nas skills
ativas. Quatro testes focados de consolidação e Learning Lab também passaram,
inclusive o caso que deve ignorar um recibo genérico sem correção observada.

Este passo comprova extração automática de uma lição de reparo em um caso
controlado. Ainda não mede ganho em tarefa nova, estabilidade estatística,
promoção nem rollback de uma skill decorrente dessa lição. Esses gates seguem
abertos na Fase 2.
