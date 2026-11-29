# Ações reais na Nara Office

A página do plugin `mission_control/dashboard` deixou de ser somente GET. Os botões **Retomar** e **Cancelar** chamam `POST /api/plugins/mission-control/missions/{mission_id}/actions`, montado sob a autenticação e o escopo de perfil já usados pelo dashboard. A API usa o mesmo `MissionStore` do CLI e retorna a projeção após a transição.

O corpo exige `action`, `expected_version` e `request_id`. A comparação de versão ocorre no mesmo `BEGIN IMMEDIATE` que grava `mission.status_changed`; uma versão velha recebe HTTP 409 sem evento novo. Repetição do mesmo `request_id` e mesmo payload reaproveita o evento existente; reutilização conflitante recebe 409. A página lê a versão da projeção mais recente, desabilita os botões durante o pedido, apresenta erro e atualiza os dados após a resposta. Cancelar pede confirmação.

**Retomar** é oferecido a `planned` e `waiting`. `needs_input` recebe 409 até reconciliação explícita. **Cancelar** é oferecido a `draft`, `planned`, `running`, `waiting` e `needs_input`. `verifying` e estados terminais não têm o botão, conforme as transições do contrato.

Cancelar registra somente a mudança da missão para `cancelled`: não afirma que efeitos externos foram desfeitos, não transforma recibos `pending`/`unknown` em `confirmed` e não inicia retry. A projeção e a resposta exibem a contagem de efeitos ainda sem reconciliação. O supervisor deixa de agendar uma missão terminal; um worker já em execução pode continuar até o próximo checkpoint, portanto o cancelamento não é uma interrupção instantânea do processo nem substitui a reconciliação do destino.

## Prova local

- `scripts/run_tests.sh tests/plugins/mission_control/test_office_actions.py tests/plugins/mission_control/test_dashboard_api.py tests/plugins/mission_control/test_store.py -q`: 11 testes passaram.
- A rota real do app recusou POST sem token (401), retomou missão planejada com token, preservou um único evento em replay, recusou versão antiga (409) e cancelou na versão atual. O `MissionStore.verify_projection` confirmou a reconstrução.
- Uma missão com receipt `unknown` recebeu 409 no clique antigo e permaneceu intacta. O cancelamento atual preservou o receipt `unknown`, retornou `unresolved_effect_count=1` e alerta; o event log ganhou somente `mission.status_changed`, sem novo receipt.
- `node --check plugins/mission_control/dashboard/dist/index.js` passou.

## Limite da superfície

`plugins/mission_control/dashboard/dist/index.js` é o único código JavaScript da Nara Office neste checkout; não há fonte anterior para gerar `dist`. A tela é um plugin do dashboard/web. O Electron nativo em `apps/desktop/src` não registra uma tela Mission Control equivalente. Esta prova cobre a página do plugin e a API autenticada local, não um clique visual em uma janela Electron nem sincronização WebSocket em tempo real (a página atualiza a cada 3 segundos).
