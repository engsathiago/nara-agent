import { expect, it } from 'vitest'

import type { MissionRow } from './api'
import { projectOfficeFloor } from './floor'

const mission = (id: string, status: string, workers: MissionRow['workers']): MissionRow => ({
  artifact_count: 0, mission_id: id, objective: id, receipt_counts: {}, status,
  tasks: [], unresolved_effect_count: 0, updated_at: '2026-11-29T00:00:00Z',
  verification_counts: {}, version: 1, workers
})

const lease = (leaseId: string, workerId: string, status: string, taskId: string) => ({
  lease_id: leaseId, worker_id: workerId, task_id: taskId, status,
  model: 'model-a', provider: 'ollama'
})

it('shows only current leased workers and never duplicates a person across tasks', () => {
  const floor = projectOfficeFloor([
    mission('running-one', 'running', [
      lease('lease-1', 'worker-a', 'claimed', 'task-1'),
      lease('lease-2', 'worker-a', 'active', 'task-2'),
      lease('lease-3', 'worker-old', 'released', 'task-3')
    ]),
    mission('running-two', 'verifying', [lease('lease-4', 'worker-a', 'active', 'task-4')]),
    mission('finished', 'completed', [lease('lease-5', 'worker-ghost', 'active', 'task-5')])
  ])

  expect(floor.missionCount).toBe(2)
  expect(floor.desks).toEqual([{
    workerId: 'worker-a', status: 'active', taskCount: 3, missionCount: 2,
    model: 'model-a', provider: 'ollama'
  }])
})
