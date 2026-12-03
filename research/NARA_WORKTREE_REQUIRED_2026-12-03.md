# Delegação com worktree exigida — 03/12/2026

Antes desta alteração, `delegation.worktree_isolation: true` podia seguir no
diretório compartilhado se o terminal não fosse local, a pasta não estivesse
em um repositório Git ou `git worktree add` falhasse. O caminho
`_create_isolated_worktree` retornava `None` e o filho continuava.

Agora a opção é um requisito de admissão: somente `false` permite `None`.
Quando `true`, backend não local e criação ausente ou falha retornam erro
explícito. `_run_single_child` registra `status=error`, encerra o filho e não
chama o modelo nem executa a tarefa do filho. O teste exercita a chamada real do
dispatcher com um filho que falharia caso `run_conversation` fosse alcançado.
Os testes existentes de criação, inspeção e retenção de worktree continuam
passando; o conjunto direcionado teve 38 testes verdes.

Este gate demonstra recusa correta quando a **opção de worktree** não pode ser
honrada. Worktree separa a pasta inicial de edição, mas não confina acesso a
outros caminhos, credenciais, rede ou ferramentas. Agent Profiles completos e
isolamento dos workers convencionais permanecem pendentes.
