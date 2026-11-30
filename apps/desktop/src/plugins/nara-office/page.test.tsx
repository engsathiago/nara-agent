import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

// Use the app's real profile/connection atoms, so Office's query keys follow the owner.
// eslint-disable-next-line no-restricted-imports
import { registerPluginLocales } from '@/i18n/plugin-i18n'
// eslint-disable-next-line no-restricted-imports
import { $activeGatewayProfile } from '@/store/profile'
// eslint-disable-next-line no-restricted-imports
import { setConnection } from '@/store/session'

import type { MissionRow, OfficeRest, OfficeState } from './api'
import { OFFICE_LOCALES } from './i18n'
import { OfficePage } from './page'

const mission = (status: string, version: number): MissionRow => ({
  artifact_count: 0, mission_id: 'office-one', objective: 'Finish report',
  receipt_counts: {}, status, tasks: [], unresolved_effect_count: 0,
  updated_at: '2026-11-29T00:00:00Z', verification_counts: {}, version, workers: []
})

const state = (row: MissionRow): OfficeState => ({
  activity: [], activity_available: true, authority: 'mission_control', missions: [row],
  summary: { active: row.status === 'running' ? 1 : 0, artifacts: 0, missions: 1, workers: 0 }
})

it('shows only tool activity returned by the profile-scoped Office API', async () => {
  const rest: OfficeRest = async () => ({ ...state(mission('running', 1)), activity: [{
    event_id: 'hashed-event', mission_id: 'office-one', task_id: 'task-one', worker_id: 'worker-one',
    kind: 'tool.completed', status: 'ok', tool: 'terminal', duration_ms: 12,
    occurred_at: '2026-11-29T12:00:00Z'
  }] }) as never

  mount(rest)
  expect(await screen.findByRole('region', { name: 'Recent tool activity' })).toBeTruthy()
  expect(await screen.findByText('terminal')).toBeTruthy()
  expect(screen.getByText(/worker-one.*office-one.*task-one/)).toBeTruthy()
})

let disposeLocales: () => void

beforeEach(() => {
  $activeGatewayProfile.set('default')
  setConnection(null)
  disposeLocales = registerPluginLocales('mission-control', OFFICE_LOCALES)
})

afterEach(() => {
  cleanup()
  disposeLocales()
  $activeGatewayProfile.set('default')
  setConnection(null)
  vi.restoreAllMocks()
})

const mount = (rest: OfficeRest) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <OfficePage rest={rest} />
  </QueryClientProvider>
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
