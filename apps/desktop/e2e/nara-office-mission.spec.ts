/** A CLI mission is the same durable mission the native Desktop page resumes. */
import { execFileSync } from 'node:child_process'
import path from 'node:path'

import { type MockBackendFixture, setupMockBackend, waitForAppReady } from './fixtures'
import { expect, test } from './test'

const REPO_ROOT = path.resolve(import.meta.dirname, '../../..')
const CLI_PYTHON = path.join(REPO_ROOT, 'scripts/nara-python')
let fixture: MockBackendFixture | null = null
const previousPython = process.env.NARA_DESKTOP_PYTHON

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
    env: { ...process.env, HOME: sandbox.root, NARA_HOME: sandbox.naraHome }
  })

  return JSON.parse(output) as Record<string, unknown>
}

test.beforeAll(async () => {
  // PM keeps its venv outside the checkout; point the source backend at that selected interpreter.
  process.env.NARA_DESKTOP_PYTHON = selectedPython()
  fixture = await setupMockBackend()
})

test.afterAll(async () => {
  await fixture?.cleanup()
  fixture = null

  if (previousPython === undefined) {delete process.env.NARA_DESKTOP_PYTHON}
  else {process.env.NARA_DESKTOP_PYTHON = previousPython}
})

test('CLI-created mission resumes from the native Office page with one event', async () => {
  const { page } = fixture!

  await waitForAppReady(fixture!, 120_000)
  missionCli('create', 'Native mission proof', '--criterion', 'verified', '--mission-id', 'native-office-proof')
  missionCli('transition', 'native-office-proof', 'planned')

  await page.getByRole('button', { name: 'Nara Office' }).click()
  await expect(page).toHaveURL(/#\/nara-office$/)
  await expect(page.getByText('Native mission proof')).toBeVisible({ timeout: 30_000 })
  await page.getByRole('button', { name: 'Resume' }).click()
  await expect(page.getByText('Mission native-office-proof: running')).toBeVisible({ timeout: 30_000 })

  const persisted = missionCli('show', 'native-office-proof', '--events')

  expect(persisted.status).toBe('running')
  expect((persisted.events as Array<{ event_type: string }>).map(event => event.event_type)).toEqual([
    'mission.created', 'mission.status_changed', 'mission.status_changed'
  ])
})
