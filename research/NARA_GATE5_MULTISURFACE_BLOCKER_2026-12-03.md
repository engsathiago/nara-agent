# Gate 5 local: terminal → browser → desktop na mesma missão (bloqueado)

Em 03/12/2026, uma bancada descartável tentou acionar `terminal`,
`browser_exec` e `computer_use` por `model_tools.handle_function_call` na
missão `owned-multisurface-v1`. O Capability Router escolheu e registrou a
rota antes de cada etapa. A página HTTP, a janela AppKit e o perfil foram
criados apenas em `/private/tmp/`.

O terminal calculou o SHA-256 da página própria. O navegador submeteu o
formulário uma vez; a leitura separada do contador do servidor confirmou
**um POST** em cada tentativa. No último banco descartável,
`/private/tmp/nara-multisurface-live-20261203-3/missions.db`, os recibos de
rota e efeito de terminal e navegador estão `confirmed`. A rota de desktop
também foi registrada; não houve recibo de efeito de desktop, verificação
final ou conclusão da missão. O perfil descartável conserva status `running`
como evidência incompleta, sem promoção do gate.

| Tentativa | Recibo local | Bloqueio |
| --- | --- | --- |
| Janela AppKit própria após browser | `/private/tmp/nara-multisurface-live-20261203-1/result.json` | Botão ausente da captura AX |
| `computer_use focus_app(raise_window=true)` | `/private/tmp/nara-multisurface-live-20261203-2/result.json` | `bring_to_front` aceitou o pedido, mas não verificou processo ativo, janela em foco ou frontmost |
| Ativação restrita do processo próprio antes da captura | `/private/tmp/nara-multisurface-live-20261203-3/result.json` | Captura AX retornou `capture_unavailable` |
| Controle em `.app` descartável separado | `/private/tmp/nara-coordinate-packaged-probe-20261203/result.json` | Captura AX vazia, sem clique |

A última tentativa foi iniciada com
`scripts/run-in-nara-env scripts/nara-python -m evals.computer_control_gate.run_multisurface --root /private/tmp/nara-multisurface-live-20261203-3`.
O módulo era uma bancada experimental não incluída no repositório após o
bloqueio; o comando documenta a execução histórica, não uma receita pronta.
O `computer_use` apontou para
`/Applications/CuaDriver.app/Contents/MacOS/cua-driver`; o serviço local se
identificou como 0.23.2. Nenhum driver foi atualizado. A versão por si só não
estabelece a causa da captura vazia.

O código da bancada recusou input quando não encontrou o botão AX. Nenhum
clique ou digitação de desktop foi enviado. O servidor e as sessões de
navegador foram encerrados, as janelas próprias foram terminadas, e uma busca
por seus nomes de processo não encontrou instâncias remanescentes. Próximo
passo: recuperar a observação AX da janela própria, repetir o gate completo e
confirmar os três efeitos pelo arquivo, servidor e marcador do aplicativo.
