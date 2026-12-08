import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

// Use the app's real profile/connection atoms, so Office's query keys follow the owner.
// eslint-disable-next-line no-restricted-imports
import { I18nProvider } from '@/i18n/context'
// eslint-disable-next-line no-restricted-imports
import { registerPluginLocales } from '@/i18n/plugin-i18n'
// eslint-disable-next-line no-restricted-imports
import { registerAppLocale } from '@/i18n/registry'
// eslint-disable-next-line no-restricted-imports
import { $activeGatewayProfile } from '@/store/profile'
// eslint-disable-next-line no-restricted-imports
import { setConnection } from '@/store/session'

import type { MissionRow, OfficeRest, OfficeState, WorkerDetail } from './api'
import { OFFICE_LOCALES } from './i18n'
import { OfficePage } from './page'

const mission = (status: string, version: number): MissionRow => ({
  artifact_count: 0, mission_id: 'office-one', objective: 'Finish report',
  receipt_counts: {}, status, tasks: [], unresolved_effect_count: 0,
  updated_at: '2026-11-29T00:00:00Z', verification_counts: {}, version, workers: []
})

const state = (row: MissionRow): OfficeState => ({
  activity: [], activity_available: true, authority: 'mission_control', missions: [row],
  tool_failures: { count: 0, recent: [] }, tool_failures_available: true,
  summary: { active: row.status === 'running' ? 1 : 0, artifacts: 0, missions: 1, workers: 0 }
})

it('hides pause for a job without a resumable pause checkpoint', async () => {
  const row = { ...mission('running', 2), pause_supported: false }
  const rest: OfficeRest = async () => state(row) as never

  mount(rest)
  expect(await screen.findByText('Finish report')).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Pause new work' })).toBeNull()
})

it.each([
  ['en', 'Contracted mission request cap: US$0.025.', 'Conservative reservations: US$0.01; available for further reservations: US$0.015. This is not confirmed billing.'],
  ['pt-br', 'Teto contratado das requisições da missão: US$ 0,025.', 'Reservas conservadoras: US$ 0,01; disponível para novas reservas: US$ 0,015. Isso não é cobrança confirmada.']
])('shows persisted reservations separately from billing in %s', async (locale, label, reserved) => {
  const row = { ...mission('running', 1), worker_budget_usd: .025,
    request_cost_ledger: { state: 'available' as const, reserved_usd: .01, remaining_usd: .015 } }

  const rest: OfficeRest = async () => state(row) as never

  mount(rest, locale)
  expect(await screen.findByText(label, { exact: false })).toBeTruthy()
  expect(screen.getByText(reserved, { exact: false })).toBeTruthy()
})

it.each([
  ['not_open', 'No request reservation ledger has been opened for this mission.'],
  ['unavailable', 'Request reservation ledger is temporarily unavailable.'],
  ['mismatch', 'Request reservation ledger does not match the declared cap.']
] as const)('does not display a fabricated zero for %s ledger state', async (ledgerState, label) => {
  const row = { ...mission('running', 1), worker_budget_usd: .025,
    request_cost_ledger: { state: ledgerState } }

  const rest: OfficeRest = async () => state(row) as never

  mount(rest)
  expect(await screen.findByText(label, { exact: false })).toBeTruthy()
})

it.each([
  ['en', 'Failed tool calls', 'File writing'],
  ['pt-br', 'Chamadas de ferramenta com falha', 'Gravação de arquivo']
])('shows recorded failed tool calls in %s', async (locale, label, toolLabel) => {
  const rest: OfficeRest = async () => ({
    ...state(mission('running', 1)),
    tool_failures: { count: 1, recent: [{ event_id: 'failure-one', mission_id: 'office-one',
      task_id: 'task-one', tool: 'write_file', occurred_at: '2026-11-29T12:00:00Z' }] }
  }) as never

  const { container } = mount(rest, locale)
  const failures = await screen.findByRole('region', { name: label })
  expect(within(failures).getByText(toolLabel)).toBeTruthy()
  expect(within(failures).getByText('office-one / task-one')).toBeTruthy()
  expect([...container.querySelectorAll('.office-summary strong')].at(-1)?.textContent).toBe('1')
})

it.each([
  ['en', 'File reading', 'Finished · failed', 'Tool activity', 'Finished · unknown'],
  ['pt-br', 'Leitura de arquivo', 'Encerrada · falhou', 'Atividade de ferramenta', 'Encerrada · desconhecido']
])('describes recorded activity in %s without inventing success or worker ownership', async (locale, readLabel, failedLabel, fallbackLabel, unknownLabel) => {
  const event = {
    event_id: 'hashed-event', mission_id: 'office-one', task_id: 'task-one', worker_id: 'worker-one',
    kind: 'tool.completed', status: 'failed', tool: 'read_file', duration_ms: 12,
    occurred_at: '2026-11-29T12:00:00Z'
  }

  const rest: OfficeRest = async () => ({ ...state(mission('running', 1)), activity: [event,
    { ...event, event_id: 'unknown-event', tool: 'mcp_custom_lookup', status: 'unknown' },
    { ...event, event_id: 'prototype-event', tool: 'constructor', status: '__proto__' }
  ] }) as never

  mount(rest, locale)
  expect(await screen.findByText(readLabel)).toBeTruthy()
  expect(screen.getByText(failedLabel)).toBeTruthy()
  expect(screen.getAllByText(fallbackLabel)).toHaveLength(2)
  expect(screen.getAllByText(unknownLabel)).toHaveLength(2)
  expect(screen.getByText('read_file')).toBeTruthy()
  expect(screen.getByText('mcp_custom_lookup')).toBeTruthy()
  expect(screen.getByText('constructor')).toBeTruthy()
  expect(screen.getAllByText(/worker-one.*office-one.*task-one/)).toHaveLength(3)
  expect(screen.queryByRole('button', { name: /worker-one/ })).toBeNull()
})

let disposeLocales: () => void
let disposeAppLocale: () => void

beforeEach(() => {
  $activeGatewayProfile.set('default')
  setConnection(null)
  disposeLocales = registerPluginLocales('mission-control', OFFICE_LOCALES)
  // Portuguese arrives through the installed language pack, not the bundled catalog.
  disposeAppLocale = registerAppLocale('pt-br', { endonym: 'Português (Brasil)' }, 'backend')
})

afterEach(() => {
  cleanup()
  disposeLocales()
  disposeAppLocale()
  $activeGatewayProfile.set('default')
  setConnection(null)
  vi.restoreAllMocks()
})

const mount = (rest: OfficeRest, locale = 'en') => render(
  <I18nProvider configClient={null} initialLocale={locale}>
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <OfficePage rest={rest} />
    </QueryClientProvider>
  </I18nProvider>
)

it('reads the canonical mission and resumes through the versioned plugin REST door', async () => {
  let current = mission('planned', 2)
  const calls: Array<{ path: string; options: unknown }> = []

  const rest: OfficeRest = async (path, options) => {
    calls.push({ path, options })

    if (!options) {return state(current) as never}
    expect(options).toMatchObject({ method: 'POST', body: { action: 'resume', expected_version: 2 } })
    current = mission('running', 3)

    return { mission: current, event_count: 3, effect_warning: null } as never
  }

  mount(rest)
  expect(await screen.findByText('Finish report')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Resume' }))
  expect(await screen.findByText('Mission office-one: running')).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Resume' })).toBeNull()
  expect(calls.some(call => call.path === '/missions/office-one/actions')).toBe(true)
  expect(calls.filter(call => call.path === '/state').length).toBeGreaterThanOrEqual(2)
})

it('pauses new mission work and resumes through the same versioned REST door', async () => {
  let current = mission('running', 2)
  const actions: string[] = []

  const rest: OfficeRest = async (_path, options) => {
    if (!options) {return state(current) as never}
    const body = options.body as { action: string; expected_version: number }

    expect(body.expected_version).toBe(current.version)
    actions.push(body.action)
    current = mission(body.action === 'pause' ? 'paused' : 'running', current.version + 1)

    return { mission: current, event_count: current.version, effect_warning: null } as never
  }

  mount(rest)
  fireEvent.click(await screen.findByRole('button', { name: 'Pause new work' }))
  expect(await screen.findByText('Mission office-one: paused')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Resume' }))
  expect(await screen.findByText('Mission office-one: running')).toBeTruthy()
  expect(actions).toEqual(['pause', 'resume'])
})

it('reassigns a queued mission task through Office REST and refreshes the canonical owner', async () => {
  let current: MissionRow = { ...mission('running', 3), tasks: [{ task_id: 'task-one', status: 'todo',
    assignment: { status: 'ready', assignee: 'writer', reassignable: true } }] }

  const writes: Array<{ path: string; body: unknown }> = []

  const rest: OfficeRest = async (path, options) => {
    if (!options) {return { ...state(current), operator_profiles: ['writer', 'reviewer'] } as never}
    writes.push({ path, body: options.body })
    current = { ...current, tasks: [{ ...current.tasks[0],
      assignment: { status: 'ready', assignee: 'reviewer', reassignable: true } }] }

    return { task_id: 'task-one', assignment: current.tasks[0].assignment } as never
  }

  mount(rest)
  expect(await screen.findByText('Assigned profile: writer')).toBeTruthy()
  fireEvent.change(screen.getByRole('combobox', { name: 'New profile for task-one' }), { target: { value: 'reviewer' } })
  fireEvent.click(screen.getByRole('button', { name: 'Reassign task' }))
  expect(await screen.findByText('Assigned profile: reviewer')).toBeTruthy()
  expect(writes).toEqual([{ path: '/missions/office-one/tasks/task-one/reassign',
    body: { profile: 'reviewer', expected_assignee: 'writer' } }])
})

it('stops the selected Kanban worker run through the Office lease fence', async () => {
  const current = mission('running', 3)
  current.tasks = [{ task_id: 'task-one', status: 'active',
    assignment: { status: 'running', assignee: 'writer', current_run_id: 7, reassignable: false } }]
  current.workers = [{ lease_id: 'kanban:task-one:7', worker_id: 'writer', task_id: 'task-one',
    status: 'active', presence: 'active', claimed_at: '2026-11-29T00:00:00Z', model: null, provider: null }]

  const detail: WorkerDetail = {
    authority: 'mission_control', evidence_scope: 'task',
    mission: { mission_id: 'office-one', status: 'running', version: 3, unresolved_effect_count: 0, office_action_count: 0 },
    task: { task_id: 'task-one', status: 'active', context_grant: null },
    lease: { lease_id: 'kanban:task-one:7', worker_id: 'writer', status: 'active', presence: 'active',
      claimed_at: '2026-11-29T00:00:00Z', heartbeat_at: '2026-11-29T00:00:00Z',
      expires_at: '2026-11-29T00:05:00Z', model: null, provider: null },
    ledger_available: false, activity: [], usage: null, api_retry_attempts: null,
    receipt_count: 0, receipts: [], artifact_count: 0, artifacts: []
  }

  const writes: Array<{ path: string; body: unknown }> = []

  const rest: OfficeRest = async (path, options) => {
    if (options) {
      writes.push({ path, body: options.body })
      current.tasks[0].assignment = { ...current.tasks[0].assignment!, status: 'blocked', current_run_id: null }

      return { task_id: 'task-one', run_id: 7, terminated: true, termination_attempted: true } as never
    }

    return (path === '/state' ? state(current) : detail) as never
  }

  vi.spyOn(window, 'confirm').mockReturnValue(true)
  mount(rest)
  fireEvent.click(within(await screen.findByRole('region', { name: 'Live office' })).getByRole('button', { name: /writer/ }))
  const panel = await screen.findByRole('region', { name: 'Agent details' })
  fireEvent.click(await within(panel).findByRole('button', { name: 'Stop this agent run' }))
  expect(await screen.findByText('Agent stopped on task-one; task is waiting for review.')).toBeTruthy()
  expect(writes).toEqual([{ path: '/missions/office-one/workers/kanban%3Atask-one%3A7/stop',
    body: { expected_run_id: 7 } }])
})

it('refetches after a version conflict and keeps profiles in separate caches', async () => {
  let current = mission('planned', 2)
  const reads: string[] = []

  const rest: OfficeRest = async (_path, options) => {
    const profile = $activeGatewayProfile.get()

    if (!options) {
      reads.push(profile)

      return state(profile === 'other' ? mission('waiting', 9) : current) as never
    }

    current = mission('running', 3)
    throw new Error('409: {"detail":"mission version changed"}')
  }

  mount(rest)
  expect(await screen.findByText('Finish report')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Resume' }))
  expect(await screen.findByText(/Action not applied: mission version changed/)).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Resume' })).toBeNull()
  await act(async () => { $activeGatewayProfile.set('other') })
  expect(await screen.findByRole('button', { name: 'Resume' })).toBeTruthy()
  expect(reads).toContain('default')
  expect(reads).toContain('other')
})

it('projects real worker leases into the floor without showing released or historical workers', async () => {
  const current = mission('running', 2)
  current.workers = [
    { lease_id: 'one', worker_id: 'worker-live', task_id: 'task-a', status: 'active', presence: 'active', claimed_at: '2026-11-29T00:00:00Z', model: 'glm-5.3', provider: 'ollama-cloud' },
    { lease_id: 'two', worker_id: 'worker-old', task_id: 'task-b', status: 'released', presence: 'released', claimed_at: '2026-11-29T00:00:00Z', model: '', provider: '' }
  ]
  const old = mission('completed', 3)
  old.mission_id = 'old-mission'
  old.workers = [{ lease_id: 'three', worker_id: 'worker-ghost', task_id: 'task-c', status: 'active', presence: 'active', claimed_at: '2026-11-29T00:00:00Z', model: '', provider: '' }]
  const rest: OfficeRest = async () => ({ ...state(current), missions: [current, old] }) as never

  mount(rest)
  const floor = await screen.findByRole('region', { name: 'Live office' })
  expect(within(floor).getByRole('heading', { name: 'Coordination' })).toBeTruthy()
  expect(within(floor).getByRole('heading', { name: 'Execution' })).toBeTruthy()
  expect(within(floor).getByText('worker-live')).toBeTruthy()
  expect(within(floor).getByText('ollama-cloud · glm-5.3')).toBeTruthy()
  expect(within(floor).queryByText('worker-old')).toBeNull()
  expect(within(floor).queryByText('worker-ghost')).toBeNull()
})

it('links persisted mission tasks to the current worker detail without reviving released leases', async () => {
  const current = mission('running', 2)
  current.tasks = [{ task_id: 'task-waiting', status: 'todo' },
    { task_id: 'task-live', status: 'running', title: 'Write report', parents: ['task-waiting'] }]
  current.workers = [
    { lease_id: 'old-lease', worker_id: 'worker-old', task_id: 'task-waiting', status: 'released',
      presence: 'released', claimed_at: '2026-11-29T00:00:00Z', model: null, provider: null },
    { lease_id: 'live-lease', worker_id: 'worker-live', task_id: 'task-live', status: 'active',
      presence: 'active', claimed_at: '2026-11-29T00:01:00Z', model: 'model-a', provider: 'ollama' }
  ]
  const paths: string[] = []

  const detail: WorkerDetail = {
    authority: 'mission_control', evidence_scope: 'task',
    mission: { mission_id: current.mission_id, status: 'running', version: 2, unresolved_effect_count: 0, office_action_count: 0 },
    task: { task_id: 'task-live', status: 'running', context_grant: null },
    lease: { lease_id: 'live-lease', worker_id: 'worker-live', status: 'active', presence: 'active',
      claimed_at: '2026-11-29T00:01:00Z', heartbeat_at: '2026-11-29T00:02:00Z',
      expires_at: '2026-11-29T00:07:00Z', model: 'model-a', provider: 'ollama' },
    ledger_available: false, activity: [], usage: null, api_retry_attempts: null, receipt_count: 0, receipts: [],
    artifact_count: 0, artifacts: []
  }

  const rest: OfficeRest = async path => {
    paths.push(path)

    return (path === '/state' ? state(current) : detail) as never
  }

  mount(rest)
  const tasks = await screen.findByRole('region', { name: 'Tasks for mission office-one' })
  expect(within(tasks).getByText('task-waiting')).toBeTruthy()
  expect(within(tasks).getByText('to do')).toBeTruthy()
  expect(within(tasks).getByText('task-live')).toBeTruthy()
  expect(within(tasks).getByText('Write report')).toBeTruthy()
  expect(within(tasks).getByText('Depends on task-waiting')).toBeTruthy()
  expect(within(tasks).queryByRole('button', { name: /worker-old/ })).toBeNull()
  fireEvent.click(within(tasks).getByRole('button', { name: 'View worker-live on task-live' }))
  const panel = await screen.findByRole('region', { name: 'Agent details' })
  expect(await within(panel).findByText('task-live · running')).toBeTruthy()
  expect(paths).toContain('/missions/office-one/workers/live-lease')
})

it('shows an offline desk and then a real replacement for the same task', async () => {
  const current = mission('running', 2)

  const first = { lease_id: 'one', worker_id: 'worker-old', task_id: 'task-a', status: 'active',
    presence: 'offline', claimed_at: '2026-11-29T00:00:00Z', model: null, provider: null }

  current.workers = [first]
  let replacement = false

  const rest: OfficeRest = async () => ({ ...state(current), missions: [{ ...current, workers: replacement
    ? [{ ...first, status: 'expired' }, { ...first, lease_id: 'two', worker_id: 'worker-new',
      status: 'active', presence: 'active', claimed_at: '2026-11-29T00:01:00Z' }]
    : [first] }] }) as never

  const view = mount(rest)
  const floor = await screen.findByRole('region', { name: 'Live office' })
  expect(within(floor).getByText('worker-old')).toBeTruthy()
  expect(within(floor).getByText('Offline')).toBeTruthy()
  replacement = true
  view.unmount()
  mount(rest)
  const changed = await screen.findByRole('region', { name: 'Live office' })
  expect(within(changed).getByText('worker-new')).toBeTruthy()
  expect(within(changed).queryByText('Offline')).toBeNull()
  expect(within(changed).getByText('worker-new replaced worker-old on task-a')).toBeTruthy()
  expect(OFFICE_LOCALES['pt-br']?.workers).toBe('Agentes')
})

it('opens persisted worker detail without attributing task evidence or unknown cost to a worker', async () => {
  const current = mission('running', 2)
  current.tasks = [{ task_id: 'task-a', status: 'active' }]
  current.workers = [{ lease_id: 'lease-a', worker_id: 'worker-a', task_id: 'task-a',
    status: 'active', presence: 'active', claimed_at: '2026-11-29T00:00:00Z',
    model: 'model-a', provider: 'ollama' }]
  const paths: string[] = []

  const detail: WorkerDetail = {
    authority: 'mission_control', evidence_scope: 'task',
    mission: { mission_id: 'office-one', status: 'running', version: 2, unresolved_effect_count: 0, office_action_count: 2 },
    task: { task_id: 'task-a', status: 'active', context_grant: {
      source: 'kanban-policy-v1', sha256: 'c'.repeat(64), size_bytes: 381
    } },
    lease: { lease_id: 'lease-a', worker_id: 'worker-a', status: 'active', presence: 'active',
      claimed_at: '2026-11-29T00:00:00Z', heartbeat_at: '2026-11-29T00:01:00Z',
      expires_at: '2026-11-29T00:06:00Z', model: 'model-a', provider: 'ollama' },
    ledger_available: true,
    api_retry_attempts: 2,
    api_failed_attempts: 1,
    activity: [{ event_id: 'safe-event', kind: 'tool.completed', status: 'ok', tool: 'terminal',
      turn_id: 'safe-turn', artifact_ids: ['safe-artifact'],
      duration_ms: 12, occurred_at: '2026-11-29T00:02:00Z' }],
    usage: { llm_calls: 2, input_tokens: 17, output_tokens: 8, cost_usd: null,
      cost_known_usd: .01, unknown_cost_calls: 1 },
    receipt_count: 1, receipts: [{ id: 'safe-receipt', tool: 'terminal', effect_status: 'ok',
      attempted_at: '2026-11-29T00:02:00Z', artifact_count: 1 }],
    artifact_count: 1, artifacts: [{ id: 'safe-artifact', preview_id: 'sha256:abcdef', media_type: 'text/plain', size_bytes: 12 }]
  }

  const rest: OfficeRest = async path => {
    paths.push(path)

    if (path === '/state') {return state(current) as never}

    if (path.includes('/artifacts/')) {return { content: 'verified content', media_type: 'text/plain' } as never}

    return detail as never
  }

  mount(rest)
  const floor = await screen.findByRole('region', { name: 'Live office' })
  fireEvent.click(within(floor).getByRole('button', { name: /worker-a/ }))
  const panel = await screen.findByRole('region', { name: 'Agent details' })
  expect(await within(panel).findByText('Recorded · SHA-256 cccccccccccc… · 381 bytes')).toBeTruthy()
  expect(within(panel).getByText('Failed API attempts: 1 (delivery and billing may be unknown)')).toBeTruthy()
  expect(within(panel).getByText('2 explicit Office action(s) on this mission')).toBeTruthy()
  expect(within(panel).getByText('Task claims after an expired lease: 0 (not tool or model retries)')).toBeTruthy()
  expect(within(panel).getByText('Evidence and usage belong to this task; worker attribution is not verified.')).toBeTruthy()
  expect(within(panel).getByText('Terminal command')).toBeTruthy()
  expect(within(panel).getByText('Finished · ok')).toBeTruthy()
  expect(within(panel).getByText(/Task cost: Unknown/)).toBeTruthy()
  expect(within(panel).getByText('API retry attempts started: 2')).toBeTruthy()
  expect(within(panel).getByText(/1 call\(s\) without cost/)).toBeTruthy()
  expect(within(panel).getByText('safe-artifact', { exact: false })).toBeTruthy()
  fireEvent.click(within(panel).getAllByRole('button', { name: 'View text' }).at(-1)!)
  expect(await within(panel).findByText('verified content')).toBeTruthy()
  expect(paths).toContain('/missions/office-one/workers/lease-a')
  expect(within(panel).getByRole('button', { name: 'Cancel mission' })).toBeTruthy()
  await act(async () => { $activeGatewayProfile.set('other') })
  expect(screen.queryByRole('region', { name: 'Agent details' })).toBeNull()
})

it('records a message for the exact worker run and shows the durable task thread', async () => {
  const current = mission('running', 2)
  current.tasks = [{ task_id: 'task-a', status: 'running' }]
  current.workers = [{ lease_id: 'kanban:task-a:7', worker_id: 'worker-a', task_id: 'task-a',
    status: 'active', presence: 'active', claimed_at: '2026-12-08T00:00:00Z', model: null, provider: null }]

  const detail: WorkerDetail = {
    authority: 'mission_control', evidence_scope: 'task',
    mission: { mission_id: 'office-one', status: 'running', version: 2, unresolved_effect_count: 0, office_action_count: 0 },
    task: { task_id: 'task-a', status: 'running', context_grant: null },
    lease: { lease_id: 'kanban:task-a:7', worker_id: 'worker-a', status: 'active', presence: 'active',
      claimed_at: '2026-12-08T00:00:00Z', heartbeat_at: '2026-12-08T00:00:00Z',
      expires_at: '2026-12-08T01:00:00Z', model: null, provider: null },
    conversation_available: true, conversation: [], ledger_available: true,
    api_retry_attempts: 0, activity: [], usage: null, receipt_count: 0, receipts: [],
    artifact_count: 0, artifacts: []
  }

  const sent: Array<{ path: string; body: unknown }> = []

  const rest: OfficeRest = async (path, options) => {
    if (path === '/state') {return state(current) as never}

    if (!options) {return detail as never}
    sent.push({ path, body: options.body })
    detail.conversation = [{ id: 1, role: 'operator', body: 'Check totals', created_at: '2026-12-08T00:01:00Z',
      delivery: 'recorded' }]

    return { comment_id: 1, status: 'recorded', replayed: false } as never
  }

  mount(rest)
  const floor = await screen.findByRole('region', { name: 'Live office' })
  fireEvent.click(within(floor).getByRole('button', { name: /worker-a/ }))
  const conversation = await screen.findByRole('region', { name: 'Task conversation' })
  fireEvent.change(within(conversation).getByRole('textbox', { name: 'Message this worker' }),
    { target: { value: 'Check totals' } })
  fireEvent.click(within(conversation).getByRole('button', { name: 'Record message' }))

  expect(await within(conversation).findByText('Check totals')).toBeTruthy()
  expect(within(conversation).getByText('Message recorded on the task. Follow its delivery status below.')).toBeTruthy()
  expect(within(conversation).getByText(/Recorded; awaiting agent/)).toBeTruthy()
  expect(sent).toHaveLength(1)
  expect(sent[0].path).toBe('/missions/office-one/workers/kanban%3Atask-a%3A7/messages')
  expect(sent[0].body).toMatchObject({ expected_run_id: 7, body: 'Check totals' })
})

it('reopens an archived worker conversation without offering a new send', async () => {
  const closed = mission('completed', 3)

  closed.tasks = [{ task_id: 'task-a', status: 'done' }]
  closed.workers = [{ lease_id: 'kanban:task-a:7', worker_id: 'worker-a', task_id: 'task-a',
    status: 'expired', presence: 'offline', claimed_at: '2026-12-08T00:00:00Z', model: null, provider: null }]

  const detail: WorkerDetail = {
    authority: 'mission_control', evidence_scope: 'task',
    mission: { mission_id: 'office-one', status: 'completed', version: 3, unresolved_effect_count: 0, office_action_count: 0 },
    task: { task_id: 'task-a', status: 'done', context_grant: null },
    lease: { lease_id: 'kanban:task-a:7', worker_id: 'worker-a', status: 'expired', presence: 'offline',
      claimed_at: '2026-12-08T00:00:00Z', heartbeat_at: '2026-12-08T00:00:00Z',
      expires_at: '2026-12-08T00:01:00Z', model: null, provider: null },
    conversation_available: true, conversation: [
      { id: 1, role: 'operator', body: 'Check totals', created_at: '2026-12-08T00:01:00Z',
        delivery: 'accepted' },
      { id: 2, role: 'worker', body: 'Totals checked', created_at: '2026-12-08T00:02:00Z' }
    ], ledger_available: true, api_retry_attempts: 0, activity: [], usage: null,
    receipt_count: 0, receipts: [], artifact_count: 0, artifacts: []
  }

  const rest: OfficeRest = async path => path === '/state' ? state(closed) as never : detail as never

  mount(rest)
  const tasks = await screen.findByRole('region', { name: 'Tasks for mission office-one' })

  fireEvent.click(within(tasks).getByText('Earlier worker runs (1)'))
  fireEvent.click(within(tasks).getByRole('button', { name: /View worker-a on task-a/ }))
  const conversation = await screen.findByRole('region', { name: 'Task conversation' })

  expect(within(conversation).getByText('Totals checked')).toBeTruthy()
  expect(within(conversation).getByText(/Accepted by agent; execution unconfirmed/)).toBeTruthy()
  expect(within(conversation).queryByRole('textbox', { name: 'Message this worker' })).toBeNull()
})

it('shows admitted worker tool and artifact evidence separately from task history', async () => {
  const current = mission('running', 2)
  current.tasks = [{ task_id: 'task-a', status: 'done' }]
  current.workers = [{ lease_id: 'kanban:task-a:7', worker_id: 'worker-a', task_id: 'task-a',
    status: 'active', presence: 'active', claimed_at: '2026-11-29T00:00:00Z', model: null, provider: null }]

  const detail: WorkerDetail = {
    authority: 'mission_control', evidence_scope: 'task',
    mission: { mission_id: 'office-one', status: 'running', version: 2, unresolved_effect_count: 0, office_action_count: 0 },
    task: { task_id: 'task-a', status: 'done', context_grant: null },
    lease: { lease_id: 'kanban:task-a:7', worker_id: 'worker-a', status: 'active', presence: 'active',
      claimed_at: '2026-11-29T00:00:00Z', heartbeat_at: '2026-11-29T00:01:00Z',
      expires_at: '2026-11-29T00:06:00Z', model: null, provider: null },
    ledger_available: true, activity: [], usage: null, api_retry_attempts: 1, api_failed_attempts: 2,
    receipt_count: 0, receipts: [], artifact_count: 0, artifacts: [],
    worker_evidence: {
      activity: [{ event_id: 'worker-event', kind: 'tool.completed', status: 'ok', tool: 'read_file',
        turn_id: 'worker-turn', artifact_ids: ['worker-artifact'], duration_ms: 9, occurred_at: '2026-11-29T00:02:00Z' }],
      usage: { llm_calls: 1, input_tokens: 12, output_tokens: 4, cost_usd: null,
        cost_known_usd: null, unknown_cost_calls: 1 },
      api_retry_attempts: 1, api_failed_attempts: 1,
      artifact_count: 1, artifacts: [{ id: 'worker-artifact', preview_id: null, media_type: 'text/plain', size_bytes: 24 }]
    }
  }

  const rest: OfficeRest = async path => (path === '/state' ? state(current) : detail) as never
  mount(rest)
  const floor = await screen.findByRole('region', { name: 'Live office' })
  fireEvent.click(within(floor).getByRole('button', { name: /worker-a/ }))
  const panel = await screen.findByRole('region', { name: 'Agent details' })
  expect(await within(panel).findByText('Worker run and gateway session verified against the Kanban admission.')).toBeTruthy()
  expect(within(panel).getByText('Verified worker tool log')).toBeTruthy()
  expect(within(panel).getByText('File reading')).toBeTruthy()
  expect(within(panel).getByText('Artifacts in the verified worker log (1)')).toBeTruthy()
  expect(within(panel).getByText(/Worker cost: Unknown/)).toBeTruthy()
  expect(within(panel).getByText('API retry attempts started: 1')).toBeTruthy()
  expect(within(panel).getByText('Failed API attempts: 1 (delivery and billing may be unknown)')).toBeTruthy()
  expect(within(panel).getByText('Failed API attempts: 2 (delivery and billing may be unknown)')).toBeTruthy()
  expect(within(panel).getByText('Evidence and usage belong to this task; worker attribution is not verified.')).toBeTruthy()
})
