import { type PluginLocaleBundles, usePluginI18n } from '@nara/plugin-sdk'

export const OFFICE_LOCALES: PluginLocaleBundles = {
  en: {
    nav: 'Nara Office', title: 'Nara Office', subtitle: 'Live missions from the active gateway',
    missions: 'Missions', active: 'Active', workers: 'Workers', artifacts: 'Artifacts',
    liveOffice: 'Live office', floorSource: 'Mission Control state', leadZone: 'Coordination', workZone: 'Execution',
    liveMissionCount: (count: number) => `${count} mission(s) in progress`,
    workerTasks: (tasks: number, missions: number) => `${tasks} task(s) · ${missions} mission(s)`,
    noActiveWorkers: 'No worker has an active lease.', working: 'Working', claimed: 'Assigned',
    offline: 'Offline', recentHandoffs: 'Latest handoffs',
    handoffReclaimed: (worker: string, task: string) => `${worker} reclaimed ${task}`,
    handoffReplaced: (from: string, to: string, task: string) => `${to} replaced ${from} on ${task}`,
    statusDraft: 'draft', statusPlanned: 'planned', statusRunning: 'running', statusWaiting: 'waiting',
    statusNeedsInput: 'needs input', statusVerifying: 'verifying', statusCompleted: 'completed',
    statusFailed: 'failed', statusCancelled: 'cancelled', statusPending: 'pending',
    statusOk: 'ok', statusUnknown: 'unknown',
    noMissions: 'No missions recorded yet.', unavailable: 'Mission Control is unavailable on this gateway.',
    recentActivity: 'Recent tool activity', noActivity: 'No mission tool activity recorded yet.',
    activityUnavailable: 'Tool activity is temporarily unavailable.',
    toolStarted: 'Started', toolCompleted: 'Completed', unassignedWorker: 'Worker not linked',
    retry: 'Retry', resume: 'Resume', cancel: 'Cancel', pending: 'Working…',
    unresolved: (count: number) => `${count} external effect(s) still need reconciliation`,
    cancelConfirm: (id: string, count: number) =>
      `Cancel mission ${id}?${count ? `\n${count} pending or unknown external effect(s) still need reconciliation. Cancel does not undo them.` : ''}`,
    actionDone: (id: string, status: string) => `Mission ${id}: ${status}`,
    actionFailed: (detail: string) => `Action not applied: ${detail}`,
    tasks: (count: number) => `${count} tasks`, updated: 'Updated every 3 seconds'
  },
  'pt-br': {
    nav: 'Nara Office', title: 'Nara Office', subtitle: 'Missões reais do gateway ativo',
    missions: 'Missões', active: 'Ativas', workers: 'Agentes', artifacts: 'Artefatos',
    liveOffice: 'Escritório ao vivo', floorSource: 'Estado do Mission Control', leadZone: 'Coordenação', workZone: 'Execução',
    liveMissionCount: (count: number) => `${count} ${count === 1 ? 'missão' : 'missões'} em andamento`,
    workerTasks: (tasks: number, missions: number) => `${tasks} ${tasks === 1 ? 'tarefa' : 'tarefas'} · ${missions} ${missions === 1 ? 'missão' : 'missões'}`,
    noActiveWorkers: 'Nenhum agente com tarefa ativa.', working: 'Trabalhando', claimed: 'Designado',
    offline: 'Sem conexão', recentHandoffs: 'Últimas retomadas e substituições',
    handoffReclaimed: (worker: string, task: string) => `${worker} reassumiu a tarefa ${task}`,
    handoffReplaced: (from: string, to: string, task: string) => `${to} substituiu ${from} na tarefa ${task}`,
    statusDraft: 'rascunho', statusPlanned: 'planejada', statusRunning: 'em execução',
    statusWaiting: 'aguardando', statusNeedsInput: 'precisa de resposta', statusVerifying: 'em verificação',
    statusCompleted: 'concluída', statusFailed: 'falhou', statusCancelled: 'cancelada',
    statusPending: 'pendente', statusOk: 'concluída', statusUnknown: 'desconhecido',
    noMissions: 'Nenhuma missão registrada.', unavailable: 'Mission Control indisponível neste gateway.',
    recentActivity: 'Atividade recente das ferramentas', noActivity: 'Nenhuma atividade de ferramenta registrada em missões.',
    activityUnavailable: 'A atividade das ferramentas está temporariamente indisponível.',
    toolStarted: 'Iniciada', toolCompleted: 'Concluída', unassignedWorker: 'Agente sem vínculo',
    retry: 'Tentar novamente', resume: 'Retomar', cancel: 'Cancelar', pending: 'Executando…',
    unresolved: (count: number) => `${count} efeito(s) externo(s) ainda exigem reconciliação`,
    cancelConfirm: (id: string, count: number) =>
      `Cancelar a missão ${id}?${count ? `\n${count} efeito(s) pendente(s) ou desconhecido(s) ainda exigem reconciliação. Cancelar não os desfaz.` : ''}`,
    actionDone: (id: string, status: string) => `Missão ${id}: ${status}`,
    actionFailed: (detail: string) => `Ação não aplicada: ${detail}`,
    tasks: (count: number) => `${count} tarefas`, updated: 'Atualização a cada 3 segundos'
  }
}

export const useOfficeText = () => usePluginI18n('mission-control')
