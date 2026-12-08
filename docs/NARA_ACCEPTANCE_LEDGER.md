# Estado dos gates da Nara — 08/12/2026

Este quadro acompanha a entrega de desenvolvimento. O critério de aceite continua em
[`NARA_DATASHEET.md`](../NARA_DATASHEET.md) e [`NARA_BUILD_CONTRACT.md`](../NARA_BUILD_CONTRACT.md).
`Código presente` e uma fixture local não encerram um gate que pede modelo, dispositivo,
serviço externo ou período de observação real. As provas abaixo delimitam o que foi observado;
nenhuma fase é declarada globalmente concluída por inferência.

| Entrega | Evidência disponível | Prova ainda necessária |
| --- | --- | --- |
| Fase 0 — identidade e base | Comando `nara` no checkout publicado; [migração](../research/NARA_RENAME_VALIDATION_2026-11-17.md) e [publicação](../research/NARA_PUBLICATION_2026-11-25.md) documentadas. | Instalação limpa da versão de desenvolvimento e inventário de recursos no perfil de destino. |
| Fase 1 — missão durável | Mission Store, receipts, artifacts e recuperação local; [ensaio de reconciliação](../research/NARA_OFFICE_RECONCILIATION_E2E_2026-12-03.md). | Executar uma missão útil instalada, interromper após efeito externo e conferir retomada e verificação independente no destino escolhido. |
| Fase 1B e Fase 7 — voz | Ponte de presença, barge-in sintético e treino experimental que seleciona apenas clipes reais de desenvolvimento; [gate local](../research/NARA_VOICE_PRESENCE_GATE_INTEGRITY_2026-12-04.md). | Gravar o conjunto humano PT-BR, executar o treino e medir wake, falsos disparos, microfone, alto-falante, interrupção e reconexão no hardware alvo. O [protocolo do conjunto](../evals/voice_presence/DATASET.md) exige 100 positivos reais e 8 horas negativas antes da promoção. |
| Fase 2 — memória e transferência | Fixture determinística entre sessões e [painel ZIP com modelo real](../research/NARA_ZIP_MULTICASE_GAIN_2026-12-07.md); nenhuma skill desse painel foi ativada. | Repetir tarefas novas em sessões novas com e sem experiência, sob orçamento e ferramentas equivalentes, incluindo variância e rollback. |
| Fase 3 — estudo autônomo | Gateway criou estudo a partir de lacuna; [piloto local](../research/NARA_BACKGROUND_STUDY_LOCAL_PILOT_2026-12-07.md) rejeitou candidata sem ganho. | Uma falha real deve gerar lacuna, pesquisa, prática e solução de caso novo, sem expor a resposta reservada. |
| Fase 4 — evolução | Variante, canário e rollback funcionam em fixture; ingestão de mídia tem procedência. | Demonstrar ganho repetido em tarefas novas com modelo real e limiares congelados; manter a mesma versão na tarefa em andamento. |
| Fase 5 — equipe e modelos | Resolver, Legião e workers integrados; [comparação local de modelos](../research/NARA_GATE3_QWEN4_QWEN27_SELECTION_2026-12-04.md) cobriu uma bancada pequena. | Comparar equipe e agente único em tarefas representativas, com qualidade, tempo, retrabalho e custo total. |
| Fase 6 — apps e frota | Acesso local a apps e provas pontuais de failover; [missão com failover de provider](../research/NARA_PROVIDER_FAILOVER_MISSION_RESULT_2026-12-06.md). | Queda de uma máquina e retomada em outra, com artefatos e versões corretos, sem repetir efeitos confirmados. VPS/SSH fica para a etapa posterior combinada. |
| Fase 8 — Nara Office | Desktop e Web projetam missão e workers reais; [mensagens e recibos de aceite](../research/NARA_OFFICE_WORKER_MESSAGES_2026-12-08.md). | Na instalação dev, fechar e reabrir o Office durante trabalho real, conferir histórico e efeito da orientação enviada ao worker. Aceite do canal não comprova compreensão ou execução. |
| Fase 9 — políticas próprias | [PDP e especificação](NARA_POLICY_SPEC.md) verificados localmente; perfil inicial `observe_only`. | Aprovar regras de produção e verificar atores, permissões, privacidade e consistência no destino real antes de promovê-las. |
| Fase 10 — distribuição | Fonte pública, [operação e backup](NARA_OPERATIONS.md), restauração local e [pacote bundled macOS atual](../research/NARA_BUNDLED_MACOS_BUILD_2EBE0D2_2026-12-08.md) com integridade verificada. | Instalar, atualizar e restaurar na plataforma escolhida; assinatura, feed e testes nas demais plataformas permanecem separados. |
| Trading Lab A1–A3 | Backtest reproduzível e mecanismo paper com [recibo prospectivo sintético](../research/NARA_TRADING_PAPER_PROSPECTIVE_MECHANISM_2026-11-29.md). | Período paper com feed real e futuro; live exige adapter de corretora, política da Fase 9 e autorização específica. |
| Reverse Engineering Lab B1–B3 | Análise estática e [APK real](../research/NARA_REA_ANDROID_DEEP_AUDIT_2026-11-29.md), recuperação local e [reconstrução de fixture própria](../research/NARA_REA_B3_RECONSTRUCTION_2026-11-29.md). | Ampliar B2 para runtime/firmware e B3 para reconstruções independentes em novos casos, com comparação previamente definida. |

## Ordem enxuta para a instalação dev

1. Fixar um commit limpo de `main`, instalar em perfil isolado e executar o caminho
   CLI → gateway → Office → missão → tarefa Kanban → artefato → verificador. Guardar
   IDs, estado final e recibos; não repetir a suíte inteira após cada ajuste.
2. Exercitar uma falha de continuidade e a conversa com um worker real no mesmo perfil.
   O Office deve distinguir nota registrada, aceita pelo canal e resultado verificado.
3. Rodar uma única avaliação pareada de aprendizado com protocolo congelado; registrar
   custo, score por caso, tentativas e decisão de promoção ou rejeição.
4. Repetir somente os gates do recurso alterado após cada correção. Voz acústica,
   paper futuro, trading live, frota remota e distribuição têm protocolos próprios e
   não são considerados aprovados pela instalação básica.

O [handoff de desenvolvimento](NARA_DEV_HANDOFF.md) contém o limite dos testes
locais reduzidos. Este quadro será atualizado por evidência nova, sem transformar
uma intenção ou um teste sintético em capacidade operacional.
