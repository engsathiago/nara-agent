# TAR v2: três casos corretos, uma falha de formato

Protocolo congelado em `a54292ecefa1c4edd6c5ea95fe66e3af58a962c9`
antes das quatro chamadas. Cada caso de desenvolvimento usou exatamente
uma chamada reportada pelo retorno por turno da Nara; o modelo solicitado e
reportado foi `ollama-cloud/glm-5.3`, sem digest imutável. Não houve
transferência, holdout, canário ou skill.

PAX, diretórios e bytes produziram scripts que acertaram o manifesto nas
duas execuções locais independentes (1,0/1,0 por caso). O retorno do caso
symlink/hard link misturou prosa ao script, contrariando o contrato de
Python puro; o parser deu `SyntaxError`, e esse caso não recebeu nota de
tarefa. Assim, **não foi demonstrada falha semântica reproduzível** em TAR.
Os três casos pontuados mostram efeito teto nesta triagem curta. A falha de
formato exige observação própria, mas não prova que instrução estudada
melhoraria a execução do agente.

O contador de sessão variou entre 0 e 1 mesmo com uma chamada por turno;
o contador por turno funcionou como pré-registrado. O custo em USD segue
desconhecido. Uma varredura dos 72 arquivos do perfil e de stdout/stderr
encontrou zero ocorrências da chave. Evidência resumida em
`research/evidence/NARA_TAR_BASELINE_CALIBRATION_V2_2026-11-29.json`.

Não haverá TAR v3 nem estudo automático nesta etapa. O próximo desenho
deve medir uma tarefa nova end-to-end com Nara, terminal, ferramentas e
orçamento idênticos para baseline/candidata. Antes de reservar holdout,
precisa mostrar em desenvolvimento uma fraqueza real e reproduzível do
baseline, sem reutilizar os casos TAR v1/v2 como transferência ou canário.
