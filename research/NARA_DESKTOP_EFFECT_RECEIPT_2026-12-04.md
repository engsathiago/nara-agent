# Recibo de efeito incerto do desktop — 04/12/2026

Na prova real de três superfícies, o `computer_use` respondeu `ok: true` ao
clique AX, mas trouxe `effect: unverifiable` e pediu confirmação por estado
novo. O aplicativo escreveu o marcador independente `clicked`, que permitiu
ao verificador da bancada concluir o efeito. O hook geral de Mission Control,
quando ligado a uma tarefa real, antes classificava qualquer chamada com
status de ferramenta `ok` como recibo `confirmed`, sem distinguir esses dois
fatos.

O hook agora guarda `observed_result.status=ok` para a execução da ferramenta
e `observed_result.tool_effect=unverifiable` para o efeito. O recibo fica
`unknown`, com a explicação de que exige verificação independente. Uma
resposta `ok: false` sem efeito incerto explícito fica `failed`. Cancelamento
e timeout continuam `unknown`. A transição posterior de `unknown` para
`confirmed` permanece disponível ao verificador que observar o destino.

O teste de integração passa pelo `model_tools.handle_function_call`, pelo
hook de pré-chamada, pelo dispatch e pelo hook de pós-chamada com o formato
real do resultado de clique; o recibo final permanece `unknown`. Isso prova a
classificação no caminho de execução com backend controlado. A prova com
LLM real escolhendo e verificando a ação continua pendente.
