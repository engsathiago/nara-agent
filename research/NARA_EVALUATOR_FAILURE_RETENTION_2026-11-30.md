# Evidência de avaliações sem nota

No commit `344ee9fc`, um avaliador que terminava com exit 7 perdia seu
`worker.stderr` quando o diretório temporário era removido. A execução comparativa
usou o mesmo script sintético antes e depois: o baseline lançou `ValueError`
sem recibo; a alteração lançou `EvaluationFailure` com o log preservado por hash.
O conteúdo retido foi `synthetic terminal syntax failure`. Nenhuma execução
recebeu nota. O [comparativo e seus arquivos](evidence/evaluator_failure_retention_2026-11-30/comparison.json)
preservam os hashes e os bytes do recibo e do diagnóstico.

O runner agora conserva recibos de erro de processo, timeout, falha de inicialização
e resposta inválida. O supervisor Docker declara seus logs; avaliações genéricas
podem declarar até oito arquivos locais. O limite é 64 KiB por texto arquivado,
com indicação de truncamento. A credencial explicitamente encaminhada ao
avaliador é removida antes da gravação. Isso não constitui detecção universal
de segredos nem limite total de saída do subprocesso.

A prova pelo comando registrado `study-run` produziu falha no holdout,
manteve a lacuna sem solução, reteve o recibo e não enviou o diagnóstico reservado
ao gerador. A prova `study-enqueue → study-work` conservou a referência no
artefato da missão, marcou a missão como falha e não criou verificação de sucesso.
Os testes também exercitaram timeout real, saída parcial, arquivo externo
apontado por symlink e redação de uma credencial sintética. Passaram 65 testes
focados distintos de avaliação/ciclo/oráculos/fila, e os 16 checks do projeto.

O avaliador Docker também passou a respeitar o prazo externo reduzido perto
do fim de um estudo: reserva dez segundos para limpeza/resposta ou não inicia
o worker. O teste de exportação com prazo externo de dois segundos terminou
sem iniciar Docker ou inferência. Após esse ajuste, o smoke HTTP controlado
`evals.zip_docker_development` manteve nota 1,0, uma chamada de terminal e
remoção confirmada do contêiner no timeout. O grader dessa execução tem hash
`acee3beba3d31bbcb17300f55867f9d3b9d94aae0563f770414b38fb8cccf0d8`.

Não houve inferência de LLM real, repetição de painéis reservados nem promoção de
skill nesta mudança. A melhoria torna falhas observáveis; não demonstra ganho
de aprendizado. Se o processo externo morrer antes de arquivar o recibo,
a execução continua exigindo reconciliação.
