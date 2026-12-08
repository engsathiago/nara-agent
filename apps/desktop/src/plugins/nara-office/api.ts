import type { PluginRestOptions } from '@nara/plugin-sdk'

export interface MissionRow {
  mission_id: string
  objective: string
  status: string
  version: number
  pause_supported?: boolean
  worker_budget_usd?: number | null
  request_cost_ledger?: null | {
    state: 'available' | 'mismatch' | 'not_open' | 'unavailable'
    reserved_usd?: number
    remaining_usd?: number
  }
  updated_at: string
  tasks: Array<{ task_id: string; status: string; title?: null | string; parents?: string[];
    assignment?: { status: string; assignee: null | string; current_run_id?: null | number; reassignable: boolean } }>
  workers: Array<{
    lease_id: string; worker_id: string; task_id: string; status: string; presence: string
    claimed_at: string; model: null | string; provider: null | string
  }>
  receipt_counts: Record<string, number>
  unresolved_effect_count: number
  artifact_count: number
  verification_counts: Record<string, number>
}

export interface OfficeState {
  authority: 'mission_control'
  missions: MissionRow[]
  activity: OfficeActivity[]
  activity_available: boolean
  tool_failures: { count: number; recent: Array<Pick<OfficeActivity, 'event_id' | 'mission_id' | 'task_id' | 'tool' | 'occurred_at'>> }
  tool_failures_available: boolean
  summary: { missions: number; active: number; workers: number; artifacts: number }
  operator_profiles?: string[]
}

export interface OfficeActivity {
  event_id: string
  mission_id: string
  task_id: null | string
  worker_id: null | string
  kind: 'tool.completed' | 'tool.started'
  status: 'cancelled' | 'failed' | 'ok' | 'pending' | 'unknown'
  tool: string
  duration_ms: null | number
  occurred_at: string
}

export interface OfficeActionResult {
  mission: MissionRow
  event_count: number
  effect_warning: null | string
}

export interface WorkerDetail {
  authority: 'mission_control'
  evidence_scope: 'task'
  mission: Pick<MissionRow, 'mission_id' | 'status' | 'version' | 'unresolved_effect_count'> & { office_action_count: number }
  task: { task_id: string; status: string; context_grant: null | {
    source: 'kanban-policy-v1'; sha256: string; size_bytes: number
  } }
  conversation_available?: boolean
  conversation?: Array<{ id: number; role: 'operator' | 'worker'; body: string; created_at: string;
    delivery?: 'recorded' | 'accepted' }>
  lease: { lease_id: string; worker_id: string; status: string; presence: string; claimed_at: string
    heartbeat_at: string; expires_at: string; model: null | string; provider: null | string }
  ledger_available: boolean
  api_retry_attempts: null | number
  api_failed_attempts?: null | number
  activity: Array<Pick<OfficeActivity, 'event_id' | 'kind' | 'status' | 'tool' | 'duration_ms' | 'occurred_at'> & {
    turn_id: null | string; artifact_ids: string[]
  }>
  worker_evidence?: null | {
    activity: WorkerDetail['activity']; usage: WorkerDetail['usage']; api_retry_attempts: number
    api_failed_attempts?: number; artifact_count: number
    artifacts: WorkerDetail['artifacts']
  }
  usage: null | { llm_calls: number; input_tokens: null | number; output_tokens: null | number
    cost_usd: null | number; cost_known_usd: null | number; unknown_cost_calls: number }
  receipt_count: number
  receipts: Array<{ id: string; tool: string; effect_status: string; attempted_at: string; artifact_count: number }>
  artifact_count: number
  artifacts: Array<{ id: string; preview_id: null | string; media_type: string; size_bytes: null | number }>
}

export interface ArtifactPreview { content: string; media_type: string }

export type OfficeRest = <T>(path: string, opts?: PluginRestOptions) => Promise<T>

export const officeKey = (connection: null | string, profile: string) =>
  ['nara-office', connection ?? 'local', profile] as const

export async function fetchOffice(rest: OfficeRest): Promise<OfficeState> {
  const state = await rest<OfficeState>('/state')

  if (state?.authority !== 'mission_control' || !Array.isArray(state.missions) || !Array.isArray(state.activity)) {
    throw new Error('The active gateway did not return a Mission Control state')
  }

  return state
}

export async function fetchWorkerDetail(rest: OfficeRest, missionId: string, leaseId: string): Promise<WorkerDetail> {
  const detail = await rest<WorkerDetail>(`/missions/${encodeURIComponent(missionId)}/workers/${encodeURIComponent(leaseId)}`)

  if (detail?.authority !== 'mission_control' || detail.lease?.lease_id !== leaseId || !Array.isArray(detail.activity)) {
    throw new Error('The active gateway did not return a worker detail')
  }

  return detail
}

export function fetchArtifactPreview(rest: OfficeRest, missionId: string, leaseId: string, artifactId: string): Promise<ArtifactPreview> {
  return rest<ArtifactPreview>(`/missions/${encodeURIComponent(missionId)}/workers/${encodeURIComponent(leaseId)}/artifacts/${encodeURIComponent(artifactId)}`)
}

export function applyOfficeAction(
  rest: OfficeRest,
  mission: Pick<MissionRow, 'mission_id' | 'version'>,
  action: 'cancel' | 'pause' | 'resume',
  requestId: string
): Promise<OfficeActionResult> {
  return rest<OfficeActionResult>(`/missions/${encodeURIComponent(mission.mission_id)}/actions`, {
    body: { action, expected_version: mission.version, request_id: requestId },
    method: 'POST'
  })
}

export function reassignOfficeTask(
  rest: OfficeRest, missionId: string, taskId: string, profile: string, expectedAssignee: null | string
): Promise<{ task_id: string; assignment: { status: string; assignee: null | string; reassignable: boolean } }> {
  return rest(`/missions/${encodeURIComponent(missionId)}/tasks/${encodeURIComponent(taskId)}/reassign`, {
    body: { profile, expected_assignee: expectedAssignee }, method: 'POST'
  })
}

export function stopOfficeWorker(
  rest: OfficeRest, missionId: string, leaseId: string, expectedRunId: number
): Promise<{ task_id: string; run_id: number; terminated: boolean; termination_attempted: boolean }> {
  return rest(`/missions/${encodeURIComponent(missionId)}/workers/${encodeURIComponent(leaseId)}/stop`, {
    body: { expected_run_id: expectedRunId }, method: 'POST'
  })
}

export function postOfficeWorkerMessage(rest: OfficeRest, missionId: string, leaseId: string,
  runId: number, requestId: string, body: string): Promise<{ comment_id: number; status: 'recorded'; replayed: boolean }> {
  return rest(`/missions/${encodeURIComponent(missionId)}/workers/${encodeURIComponent(leaseId)}/messages`, {
    body: { expected_run_id: runId, request_id: requestId, body }, method: 'POST'
  })
}
