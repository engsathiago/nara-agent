# ZIP v8 cloud: execução correta, ganho não demonstrado

O protocolo foi congelado no commit
`336e2673c5253e7da9de0028d90bb75a7ce23644` antes da única tentativa.
A pesquisa obteve três fontes. A seleção de fonte e a geração de procedimento
reportaram `ollama-cloud/glm-5.3`; o oráculo de execução também reportou
esse provedor/modelo em seu recibo de uso. O provedor não atestou digest de
pesos. A candidata passou no preflight e pontuou 1/1 em ambos os casos de
desenvolvimento.

Nos quatro casos reservados, baseline e candidata pontuaram 1/1 em todos.
O ganho médio foi 0,0. Logo, o gate de competência não passou, apesar da
execução correta; o canário não começou e nenhuma skill foi promovida. O
resultado mostra que o agente já sabia executar esta tarefa no painel v8.
Não demonstra que o procedimento estudado melhorou seu desempenho. O job
ficou `failed` com resultado `holdout_failed`, e o runner saiu 1.

O custo em USD permaneceu desconhecido, não zero. Uma varredura de 146
arquivos do perfil descartável, stdout e stderr encontrou zero ocorrências
da chave. O v8 não será repetido ou regraduado. Próximo ensaio precisa de
tarefa distinta e calibragem do baseline em um painel de desenvolvimento
separado antes de congelar novos casos reservados; não se reduz o critério
após observar o resultado. Evidência resumida em
`research/evidence/NARA_ZIP_CLOUD_V8_2026-11-29.json`.
