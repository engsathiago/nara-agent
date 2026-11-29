# Trading Lab A2: mecanismo prospectivo em replay — 29/11/2026

O protocolo congelado em `evals/trading_paper_prospective_gate/protocol.json`
fixou fonte sintética, hash do CSV, janela 09:00–16:00 UTC, estratégia de
primeira compra acessível, taxa, slippage, limite por ordem e decisões
esperadas. O runner validou o hash e selou uma cópia do protocolo antes do
primeiro tick. Cada linha foi entregue sozinha a um processo novo com relógio
virtual. O feed completo não entrou no banco aberto pelo worker (zero linhas em
`trading_datasets` na repetição final); não foi usado
feed online nem adapter de corretora.

Na execução real local, quatro ticks produziram, na ordem: rejeição fora da
sessão, rejeição por limite de ordem, uma compra paper e rejeição fora da
sessão. O replay do tick da compra não acrescentou ordem. O auditor do ledger
confirmou uma posição fictícia e saldo 919,87996 a partir de 1.000, incluindo
slippage e taxa. Um teste com CSV alterado bloqueou antes de criar conta
paper. Os hashes e contagens estão em
`research/evidence/NARA_TRADING_PAPER_PROSPECTIVE_MECHANISM_2026-11-29.json`.

**Estado de A2:** mecanismo local verificado; período futuro real não medido.
As datas posteriores no CSV são fabricadas para este teste e não representam
observação prospectiva de mercado. Para o gate completo ainda faltam fonte
real de cotações, período e estratégia pré-registrados antes da coleta, agenda
em tempo real, tratamento de quedas de feed, relatório líquido e comparação
com benchmark por todo o intervalo. Nenhuma ordem real foi enviada.
