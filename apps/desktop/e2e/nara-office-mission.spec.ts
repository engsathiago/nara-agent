/** One durable mission and one logical session across CLI, Electron, and gateway HTTP. */
import { type ChildProcess, execFileSync, spawn } from 'node:child_process'
import net from 'node:net'
import path from 'node:path'

import { buildAppEnv, type MockBackendFixture, setupMockBackend, waitForAppReady } from './fixtures'
import { expect, test } from './test'

const REPO_ROOT = path.resolve(import.meta.dirname, '../../..')
const CLI_PYTHON = path.join(REPO_ROOT, 'scripts/nara-python')
const API_KEY = 'nara-office-e2e-local-key'
let fixture: MockBackendFixture | null = null
const previousPython = process.env.NARA_DESKTOP_PYTHON
let python = ''
let gatewayPort = 0
let gateway: ChildProcess | null = null
let gatewayLog = ''

async function freePort(): Promise<number> {
  const server = net.createServer()
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve))
  const address = server.address()

  if (!address || typeof address === 'string') {throw new Error('No loopback port')}
  await new Promise<void>((resolve, reject) => server.close(error => error ? reject(error) : resolve()))

  return address.port
}

async function api(pathname: string, method = 'GET', body?: unknown): Promise<Response> {
  return fetch(`http://127.0.0.1:${gatewayPort}${pathname}`, {
    method, headers: { Authorization: `Bearer ${API_KEY}`, 'Content-Type': 'application/json' },
    ...(body === undefined ? {} : { body: JSON.stringify(body) })
  })
}

async function startGateway(): Promise<void> {
  const sandbox = fixture!.sandbox
  gatewayLog = ''
  gateway = spawn(python, ['-m', 'gateway.run'], {
    cwd: REPO_ROOT,
    env: { ...buildAppEnv(sandbox), PYTHONPATH: REPO_ROOT,
      OPENAI_API_KEY: 'loopback-only', PYTHONUNBUFFERED: '1' },
    stdio: ['ignore', 'pipe', 'pipe']
  })
  gateway.stdout?.on('data', chunk => {gatewayLog += String(chunk)})
  gateway.stderr?.on('data', chunk => {gatewayLog += String(chunk)})
  const deadline = Date.now() + 120_000

  while (Date.now() < deadline && gateway.exitCode === null && gateway.signalCode === null) {
    try {
      const response = await api('/health')

      if (response.ok) {return}
    } catch { /* listener is still booting */ }

    await new Promise(resolve => setTimeout(resolve, 250))
  }

  throw new Error(`Gateway did not start: ${gatewayLog.slice(-4_000)}`)
}

async function stopGateway(): Promise<void> {
  const child = gateway
  gateway = null

  if (!child || child.exitCode !== null || child.signalCode !== null) {return}
  const exited = new Promise<void>(resolve => child.once('exit', () => resolve()))
  child.kill('SIGTERM')
  await Promise.race([exited, new Promise<void>(resolve => setTimeout(resolve, 5_000))])

  if (child.exitCode === null && child.signalCode === null) {child.kill('SIGKILL'); await exited}
}

function selectedPython(): string {
  return execFileSync(CLI_PYTHON, ['-c', `from pathlib import Path
import pydantic
for root in Path(pydantic.__file__).parents:
    candidate = root / 'bin' / 'python'
    if candidate.is_file():
        print(candidate)
        break`], { cwd: REPO_ROOT, encoding: 'utf8' }).trim()
}

function missionCli(...args: string[]): Record<string, unknown> {
  const sandbox = fixture!.sandbox

  const output = execFileSync(CLI_PYTHON, ['nara', 'mission', ...args], {
    cwd: REPO_ROOT,
    encoding: 'utf8',
    env: buildAppEnv(sandbox)
  })

  return JSON.parse(output) as Record<string, unknown>
}

function recordRealToolActivity(): void {
  execFileSync(CLI_PYTHON, ['-c', `from plugins.mission_control.store import MissionStore
from plugins.mission_control.workers import WorkerLeaseService
from plugins.mission_control import effect_hooks
store = MissionStore.open_default()
store.request_task('native-office-proof', 'office-activity', {'title': 'Inspect a local file'})
store.link_task('native-office-proof', 'office-activity', 'office-activity-task', 'active')
WorkerLeaseService(store).claim('native-office-proof', 'office-activity-task', 'worker-office-proof')
effect_hooks.pre_tool_call(tool_name='terminal', args={'command': 'printf local'}, task_id='office-activity-task', session_id='office-session', tool_call_id='office-tool-call', turn_id='office-turn')
effect_hooks.post_tool_call(tool_name='terminal', result='office verified artifact' + ('x' * 17000), task_id='office-activity-task', session_id='office-session', tool_call_id='office-tool-call', turn_id='office-turn', status='ok', duration_ms=12)`], {
    cwd: REPO_ROOT, encoding: 'utf8', env: buildAppEnv(fixture!.sandbox)
  })
}

function persistedToolTrace(): { turn_id: string; artifact_id: string; receipt_artifact_id: string } {
  const output = execFileSync(CLI_PYTHON, ['-c', `import json
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.store import MissionStore
mission = MissionStore.open_default().get('native-office-proof')
event = next(item for item in ExperienceLedger.open_default().events('native-office-proof') if item['kind'] == 'tool.completed')
receipt = next(iter(mission.receipts.values()))
print(json.dumps({'turn_id': event['turn_id'], 'artifact_id': event['payload']['artifact_ids'][0], 'receipt_artifact_id': receipt['artifact_ids'][0]}))`], {
    cwd: REPO_ROOT, encoding: 'utf8', env: buildAppEnv(fixture!.sandbox)
  })

  return JSON.parse(output) as { turn_id: string; artifact_id: string; receipt_artifact_id: string }
}

function changeWorkerLease(action: 'expire' | 'reclaim' | 'replace'): void {
  execFileSync(CLI_PYTHON, ['-c', `import sys
from datetime import UTC, datetime, timedelta
from plugins.mission_control.store import MissionStore
from plugins.mission_control.workers import WorkerLeaseService
service = WorkerLeaseService(MissionStore.open_default())
action = sys.argv[1]
if action in {'expire', 'replace'}:
    service.expire('native-office-proof', now=datetime.now(UTC) + timedelta(seconds=301))
if action == 'reclaim':
    service.claim('native-office-proof', 'office-activity-task', 'worker-office-proof', lease_id='office-reclaim')
if action == 'replace':
    service.claim('native-office-proof', 'office-activity-task', 'worker-office-replacement', lease_id='office-replacement')`, action], {
    cwd: REPO_ROOT, encoding: 'utf8', env: buildAppEnv(fixture!.sandbox)
  })
}

function persistedGoal(sessionId: string): { goal: string; status: string } | null {
  const sandbox = fixture!.sandbox

  const output = execFileSync(CLI_PYTHON, ['-c',
    'import sys; from nara_cli.goals import load_goal; goal = load_goal(sys.argv[1]); print(goal.to_json() if goal else "null")',
    sessionId], {
    cwd: REPO_ROOT, encoding: 'utf8',
    env: buildAppEnv(sandbox)
  })

  return JSON.parse(output) as { goal: string; status: string } | null
}

test.beforeAll(async () => {
  // PM keeps its venv outside the checkout; point the source backend at that selected interpreter.
  python = selectedPython()
  process.env.NARA_DESKTOP_PYTHON = python
  gatewayPort = await freePort()
  fixture = await setupMockBackend({ extraConfig: `platforms:\n  api_server:\n    enabled: true\n    extra:\n      host: 127.0.0.1\n      port: ${gatewayPort}\n      key: ${API_KEY}\nplatform_toolsets:\n  api_server: [mission_control]\n` })
})

test.afterAll(async () => {
  await stopGateway()
  await fixture?.cleanup()
  fixture = null

  if (previousPython === undefined) {delete process.env.NARA_DESKTOP_PYTHON}
  else {process.env.NARA_DESKTOP_PYTHON = previousPython}
})

test('CLI mission continues through native Office and a durable gateway chat', async () => {
  test.setTimeout(180_000)
  const { page } = fixture!

  await waitForAppReady(fixture!, 120_000)
  missionCli('create', 'Native mission proof', '--criterion', 'verified', '--mission-id', 'native-office-proof')
  missionCli('transition', 'native-office-proof', 'planned')
  recordRealToolActivity()
  const trace = persistedToolTrace()
  expect(trace.turn_id).toBe('office-turn')
  expect(trace.artifact_id).toBe(trace.receipt_artifact_id)

  await page.getByRole('button', { name: 'Nara Office' }).click()
  await expect(page).toHaveURL(/#\/nara-office$/)
  await expect(page.getByText('Native mission proof')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole('region', { name: 'Recent tool activity' }).getByText('terminal').first()).toBeVisible()
  await page.screenshot({ path: test.info().outputPath('office-real-activity.png') })
  await page.setViewportSize({ width: 900, height: 700 })
  expect(await page.locator('.nara-office-native').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true)
  await page.screenshot({ path: test.info().outputPath('office-real-activity-narrow.png') })
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.getByRole('button', { name: 'Resume' }).click()
  await expect(page.getByText('Mission native-office-proof: running')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole('region', { name: 'Live office' }).getByText('worker-office-proof')).toBeVisible()
  expect(await page.getByRole('region', { name: 'Live office' }).getByText('worker-office-proof').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true)
  await page.screenshot({ path: test.info().outputPath('office-live-worker-activity.png') })
  const floor = page.getByRole('region', { name: 'Live office' })
  await floor.getByRole('button', { name: /worker-office-proof/ }).click()
  const detail = page.getByRole('region', { name: 'Agent details' })
  await expect(detail.getByText('Grant record unavailable')).toBeVisible()
  await expect(detail.getByText('Evidence and usage belong to this task; worker attribution is not verified.')).toBeVisible()
  await expect(detail.getByText('1 explicit Office action(s) on this mission')).toBeVisible()
  await expect(detail.getByText(/Task cost: Unknown/)).toBeVisible()
  await expect(detail.getByRole('heading', { name: 'Receipts (1)' })).toBeVisible()
  await expect(detail.getByRole('heading', { name: 'Linked artifacts (1)' })).toBeVisible()
  await detail.getByText(/^Turn [a-f0-9]{16}/).click()
  await detail.locator('.office-worker-turn details').filter({ hasText: 'Finished · ok' }).getByText('Terminal command').click()
  await detail.getByRole('button', { name: 'View text' }).first().click()
  await expect(detail.getByText('office verified artifact')).toBeVisible()
  await page.screenshot({ path: test.info().outputPath('office-worker-detail.png') })
  await detail.getByRole('button', { name: 'Close details' }).click()
  changeWorkerLease('expire')
  await expect(floor.getByText('Offline')).toBeVisible({ timeout: 15_000 })
  await page.screenshot({ path: test.info().outputPath('office-worker-offline.png') })
  changeWorkerLease('reclaim')
  await expect(floor.getByText('worker-office-proof reclaimed office-activity-task')).toBeVisible({ timeout: 15_000 })
  await floor.getByRole('button', { name: /worker-office-proof/ }).click()
  await expect(page.getByRole('region', { name: 'Agent details' })
    .getByText('Task claims after an expired lease: 1 (not tool or model retries)')).toBeVisible()
  await page.getByRole('region', { name: 'Agent details' }).getByRole('button', { name: 'Close details' }).click()
  await page.screenshot({ path: test.info().outputPath('office-worker-reclaimed.png') })
  changeWorkerLease('replace')
  await expect(floor.getByText('worker-office-replacement replaced worker-office-proof on office-activity-task')).toBeVisible({ timeout: 15_000 })
  await expect(floor.locator('.office-floor-desk').getByText('worker-office-replacement')).toBeVisible()
  await floor.getByRole('button', { name: /worker-office-replacement/ }).click()
  await expect(page.getByRole('region', { name: 'Agent details' })
    .getByText('Task claims after an expired lease: 2 (not tool or model retries)')).toBeVisible()
  await page.getByRole('region', { name: 'Agent details' }).getByRole('button', { name: 'Close details' }).click()
  expect(await floor.locator('.office-floor-desk').getByText('worker-office-proof').count()).toBe(0)
  await expect(page.getByText('Worker not linked · native-office-proof / office-activity-task').first()).toBeVisible()
  await page.screenshot({ path: test.info().outputPath('office-worker-replaced.png') })

  const persisted = missionCli('show', 'native-office-proof', '--events')

  expect(persisted.status).toBe('running')
  expect((persisted.events as Array<{ actor_id: string; payload: { reason?: string } }>).filter(event =>
    event.actor_id === 'nara-office-user' && event.payload.reason === 'nara-office:resume')).toHaveLength(1)
  expect(Object.values(persisted.leases as Record<string, { status: string }>).map(lease => lease.status).sort())
    .toEqual(['active', 'expired', 'expired'])
  expect((persisted.events as Array<{ event_type: string }>).map(event => event.event_type)).toEqual([
    'mission.created', 'mission.status_changed', 'mission.task_requested', 'mission.task_linked',
    'mission.worker_lease_recorded', 'mission.receipt_prepared', 'mission.artifact_registered',
    'mission.receipt_settled', 'mission.status_changed',
    'mission.worker_lease_recorded', 'mission.worker_lease_recorded',
    'mission.worker_lease_recorded', 'mission.worker_lease_recorded'
  ])

  await startGateway()
  const createdResponse = await api('/api/sessions', 'POST', { id: 'api-office-proof', title: 'Mission continuation' })
  expect(createdResponse.status).toBe(201)
  const created = await createdResponse.json() as { session: { id: string } }
  const sessionId = created.session.id
  expect(sessionId).toBe('api-office-proof')

  const firstResponse = await api(`/api/sessions/${sessionId}/chat`, 'POST', {
    message: 'Continue a missão native-office-proof E2E_CALL(tool_call)[{"calls":[{"name":"nara_mission_resume","arguments":{"mission_id":"native-office-proof"}}]}]'
  })

  expect(firstResponse.status).toBe(200)
  const first = await firstResponse.json() as { session_id: string; message: { content: string } }
  expect(first.session_id).toBe(sessionId)
  expect(first.message.content).toContain('E2E_CALL_RESULT:')
  expect(first.message.content).toContain('"mission_id": "native-office-proof"')
  expect(first.message.content).toContain('"session_id": "api-office-proof"')

  const bound = missionCli('show', 'native-office-proof', '--events')
  expect((bound.goal_ref as { session_id: string; goal: string }).session_id).toBe(sessionId)
  expect((bound.goal_ref as { session_id: string; goal: string }).goal).toBe('Native mission proof')
  expect(persistedGoal(sessionId)?.goal).toBe('Native mission proof')
  expect((bound.events as Array<{ event_type: string }>).map(event => event.event_type)).toEqual([
    'mission.created', 'mission.status_changed', 'mission.task_requested', 'mission.task_linked',
    'mission.worker_lease_recorded', 'mission.receipt_prepared', 'mission.artifact_registered',
    'mission.receipt_settled',
    'mission.status_changed', 'mission.worker_lease_recorded', 'mission.worker_lease_recorded',
    'mission.worker_lease_recorded', 'mission.worker_lease_recorded', 'mission.goal_bound'
  ])

  await stopGateway()
  await startGateway()

  const followResponse = await api(`/api/sessions/${sessionId}/chat`, 'POST', {
    message: 'Continue a missão native-office-proof depois da reconexão.'
  })

  expect(followResponse.status).toBe(200)
  const follow = await followResponse.json() as { session_id: string }
  expect(follow.session_id).toBe(sessionId)
  const recovered = missionCli('show', 'native-office-proof', '--events')
  expect((recovered.goal_ref as { session_id: string }).session_id).toBe(sessionId)
  expect((recovered.events as Array<unknown>).length).toBe(14)
  expect(persistedGoal(sessionId)?.goal).toBe('Native mission proof')
  const allMissions = missionCli('list') as unknown as Array<{ mission_id: string }>
  expect(allMissions.map(mission => mission.mission_id)).toEqual(['native-office-proof'])
  const transcriptResponse = await api(`/api/sessions/${sessionId}/messages`)
  expect(transcriptResponse.status).toBe(200)
  const transcript = await transcriptResponse.json() as { session_id: string; data: Array<{ role: string; content?: string }> }
  expect(transcript.session_id).toBe(sessionId)
  expect(transcript.data.some(message => message.role === 'tool' && message.content?.includes('native-office-proof'))).toBe(true)
})
