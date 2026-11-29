/** A native Office window recovers the same mission and session after its local gateway dies. */
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import net from 'node:net'
import path from 'node:path'

import { expect, test } from '@playwright/test'

import { sandboxProcessesOf } from './core/process-census'
import { buildAppEnv, type Sandbox, setupMockBackend, waitForAppReady } from './fixtures'

const REPO_ROOT = path.resolve(import.meta.dirname, '../../..')
const PYTHON = path.join(REPO_ROOT, 'scripts/nara-python')
const MISSION_ID = 'office-reconnect-proof'
const SESSION_ID = 'office-reconnect-chat'
const API_KEY = 'office-reconnect-local-only'

function selectedPython(): string {
  return execFileSync(PYTHON, ['-c', `from pathlib import Path
import pydantic
for root in Path(pydantic.__file__).parents:
    candidate = root / 'bin' / 'python'
    if candidate.is_file():
        print(candidate)
        break`], { cwd: REPO_ROOT, encoding: 'utf8' }).trim()
}

function missionCli(sandbox: Sandbox, ...args: string[]): unknown {
  const output = execFileSync(PYTHON, ['nara', 'mission', ...args], {
    cwd: REPO_ROOT, encoding: 'utf8', env: buildAppEnv(sandbox)
  })

  return JSON.parse(output) as unknown
}

function persistedGoal(sandbox: Sandbox): null | { goal: string } {
  const output = execFileSync(PYTHON, ['-c',
    'from nara_cli.goals import load_goal; goal = load_goal("office-reconnect-chat"); print(goal.to_json() if goal else "null")'], {
    cwd: REPO_ROOT, encoding: 'utf8', env: buildAppEnv(sandbox)
  })

  return JSON.parse(output) as null | { goal: string }
}

async function freePort(): Promise<number> {
  const server = net.createServer()
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve))
  const address = server.address()

  if (!address || typeof address === 'string') {throw new Error('No loopback port')}
  await new Promise<void>((resolve, reject) => server.close(error => error ? reject(error) : resolve()))

  return address.port
}

function liveGatewayPid(sandbox: Sandbox): null | number {
  try {
    const lock = JSON.parse(fs.readFileSync(path.join(sandbox.naraHome, 'gateway.lock'), 'utf8')) as { pid: number }

    return Number.isInteger(lock.pid) && sandboxProcessesOf(sandbox.naraHome).some(proc => proc.pid === lock.pid)
      ? lock.pid : null
  } catch {
    return null
  }
}

async function api(port: number, pathname: string, method = 'GET', body?: unknown): Promise<Response> {
  return fetch(`http://127.0.0.1:${port}${pathname}`, {
    method, headers: { Authorization: `Bearer ${API_KEY}`, 'Content-Type': 'application/json' },
    ...(body === undefined ? {} : { body: JSON.stringify(body) })
  })
}

test('Office refetches its bound mission after the local gateway is killed and restarted', async () => {
  test.setTimeout(180_000)
  const previousPython = process.env.NARA_DESKTOP_PYTHON
  process.env.NARA_DESKTOP_PYTHON = selectedPython()
  const port = await freePort()
  const fixture = await setupMockBackend({ extraConfig: `platforms:\n  api_server:\n    enabled: true\n    extra:\n      host: 127.0.0.1\n      port: ${port}\n      key: ${API_KEY}\nplatform_toolsets:\n  api_server: [mission_control]\n` })
  const { app, page, sandbox } = fixture

  try {
    await waitForAppReady(fixture, 120_000)
    missionCli(sandbox, 'create', 'Recover one mission', '--criterion', 'verified', '--mission-id', MISSION_ID)
    missionCli(sandbox, 'transition', MISSION_ID, 'planned')
    await page.getByRole('button', { name: 'Nara Office' }).click()
    await expect(page.getByText('Recover one mission')).toBeVisible()
    await page.getByRole('button', { name: 'Resume' }).click()
    await expect(page.getByText(`Mission ${MISSION_ID}: running`)).toBeVisible()

    const created = await api(port, '/api/sessions', 'POST', { id: SESSION_ID, title: 'Office recovery chat' })
    expect(created.status).toBe(201)

    const chat = await api(port, `/api/sessions/${SESSION_ID}/chat`, 'POST', {
      message: `Continue a missão ${MISSION_ID} E2E_CALL(tool_call)[{"calls":[{"name":"nara_mission_resume","arguments":{"mission_id":"${MISSION_ID}"}}]}]`
    })

    expect(chat.status).toBe(200)
    expect((await chat.json() as { session_id: string }).session_id).toBe(SESSION_ID)

    const before = missionCli(sandbox, 'show', MISSION_ID, '--events') as {
      goal_ref: { session_id: string }; events: Array<{ event_type: string }>
    }

    expect(before.goal_ref.session_id).toBe(SESSION_ID)
    expect(before.events.map(event => event.event_type)).toEqual([
      'mission.created', 'mission.status_changed', 'mission.status_changed', 'mission.goal_bound'
    ])
    expect(persistedGoal(sandbox)?.goal).toBe('Recover one mission')

    const electronPid = app.process().pid
    const victim = liveGatewayPid(sandbox)

    if (!victim) {throw new Error('The lock does not identify a live sandbox gateway')}
    process.kill(victim, 'SIGKILL')
    missionCli(sandbox, 'transition', MISSION_ID, 'waiting')

    await expect.poll(() => {
      const pid = liveGatewayPid(sandbox)

      return pid && pid !== victim ? pid : null
    }, { timeout: 120_000, message: 'Electron reattached to a replacement local gateway' }).not.toBeNull()
    expect(app.process().pid).toBe(electronPid)
    expect(page.isClosed()).toBe(false)
    await expect(page).toHaveURL(/#\/nara-office$/)
    await expect(page.getByText('Recover one mission')).toBeVisible({ timeout: 60_000 })
    await expect(page.getByRole('button', { name: 'Backend ready' })).toBeVisible({ timeout: 60_000 })
    await expect(page.locator('.office-status')).toHaveText('waiting', { timeout: 60_000 })
    await expect(page.locator('.office-error')).toHaveCount(0)
    await expect(page.locator('.office-mission')).toHaveCount(1)
    await expect(page.getByRole('button', { name: 'Resume' })).toBeVisible()

    const session = await api(port, `/api/sessions/${SESSION_ID}`)
    expect(session.status).toBe(200)
    expect((await session.json() as { session: { id: string } }).session.id).toBe(SESSION_ID)
    expect(persistedGoal(sandbox)?.goal).toBe('Recover one mission')

    const recovered = missionCli(sandbox, 'show', MISSION_ID, '--events') as {
      goal_ref: { session_id: string }; events: Array<{ event_type: string }>
    }

    expect(recovered.goal_ref.session_id).toBe(SESSION_ID)
    expect(recovered.events.map(event => event.event_type)).toEqual([
      ...before.events.map(event => event.event_type), 'mission.status_changed'
    ])
    expect((missionCli(sandbox, 'list') as Array<{ mission_id: string }>).map(mission => mission.mission_id)).toEqual([MISSION_ID])
  } finally {
    await fixture.cleanup()

    if (previousPython === undefined) {delete process.env.NARA_DESKTOP_PYTHON}
    else {process.env.NARA_DESKTOP_PYTHON = previousPython}
  }
})
