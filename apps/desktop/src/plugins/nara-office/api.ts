import type { PluginRestOptions } from '@nara/plugin-sdk'

export interface MissionRow {
  mission_id: string
  objective: string
  status: string
  version: number
  updated_at: string
  tasks: Array<{ task_id: string; status: string }>
  workers: Array<{ lease_id: string; worker_id: string; task_id: string; status: string; model: string; provider: string }>
  receipt_counts: Record<string, number>
  unresolved_effect_count: number
  artifact_count: number
  verification_counts: Record<string, number>
}

export interface OfficeState {
  authority: 'mission_control'
  missions: MissionRow[]
  summary: { missions: number; active: number; workers: number; artifacts: number }
}

export interface OfficeActionResult {
  mission: MissionRow
  event_count: number
  effect_warning: null | string
}

export type OfficeRest = <T>(path: string, opts?: PluginRestOptions) => Promise<T>

export const officeKey = (connection: null | string, profile: string) =>
  ['nara-office', connection ?? 'local', profile] as const

export async function fetchOffice(rest: OfficeRest): Promise<OfficeState> {
  const state = await rest<OfficeState>('/state')

  if (state?.authority !== 'mission_control' || !Array.isArray(state.missions)) {
    throw new Error('The active gateway did not return a Mission Control state')
  }

  return state
}

export function applyOfficeAction(
  rest: OfficeRest,
  mission: Pick<MissionRow, 'mission_id' | 'version'>,
  action: 'cancel' | 'resume',
  requestId: string
): Promise<OfficeActionResult> {
  return rest<OfficeActionResult>(`/missions/${encodeURIComponent(mission.mission_id)}/actions`, {
    body: { action, expected_version: mission.version, request_id: requestId },
    method: 'POST'
  })
}
