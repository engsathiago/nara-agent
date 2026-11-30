import { type PluginLocaleBundles, usePluginI18n } from '@nara/plugin-sdk'

export const OFFICE_LOCALES: PluginLocaleBundles = {
  en: {
    nav: 'Nara Office', title: 'Nara Office', subtitle: 'Live missions from the active gateway',
    missions: 'Missions', active: 'Active', workers: 'Workers', artifacts: 'Artifacts',
    liveOffice: 'Live office', floorSource: 'Mission Control state',
    liveMissionCount: (count: number) => `${count} mission(s) in progress`,
    workerTasks: (tasks: number, missions: number) => `${tasks} task(s) · ${missions} mission(s)`,
    noActiveWorkers: 'No worker has an active lease.', working: 'Working', claimed: 'Assigned',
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
    missions: 'Missões', active: 'Ativas', workers: 'Workers', artifacts: 'Artefatos',
    liveOffice: 'Escritório ao vivo', floorSource: 'Estado do Mission Control',
    liveMissionCount: (count: number) => `${count} missão(ões) em andamento`,
    workerTasks: (tasks: number, missions: number) => `${tasks} tarefa(s) · ${missions} missão(ões)`,
    noActiveWorkers: 'Nenhum worker com lease ativo.', working: 'Trabalhando', claimed: 'Designado',
    noMissions: 'Nenhuma missão registrada.', unavailable: 'Mission Control indisponível neste gateway.',
    recentActivity: 'Atividade recente das ferramentas', noActivity: 'Nenhuma atividade de ferramenta registrada em missões.',
    activityUnavailable: 'A atividade das ferramentas está temporariamente indisponível.',
    toolStarted: 'Iniciada', toolCompleted: 'Concluída', unassignedWorker: 'Worker sem vínculo',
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
