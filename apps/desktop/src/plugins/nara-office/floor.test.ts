import { expect, it } from 'vitest'

import type { MissionRow } from './api'
import { countTaskLeaseRecoveries, projectOfficeFloor } from './floor'

const mission = (id: string, status: string, workers: MissionRow['workers']): MissionRow => ({
  artifact_count: 0, mission_id: id, objective: id, receipt_counts: {}, status,
  tasks: [], unresolved_effect_count: 0, updated_at: '2026-11-29T00:00:00Z',
  verification_counts: {}, version: 1, workers
})

const lease = (leaseId: string, workerId: string, status: string, taskId: string, claimedAt = '2026-11-29T00:00:00Z') => ({
  lease_id: leaseId, worker_id: workerId, task_id: taskId, status,
  presence: status === 'expired' ? 'offline' : status, claimed_at: claimedAt,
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
  expect(floor.handoffs).toEqual([])
  expect(floor.desks).toEqual([{
    workerId: 'worker-a', status: 'active', taskCount: 3, missionCount: 2,
    model: 'model-a', provider: 'ollama', assignments: [
      { missionId: 'running-one', taskId: 'task-1', leaseId: 'lease-1' },
      { missionId: 'running-one', taskId: 'task-2', leaseId: 'lease-2' },
      { missionId: 'running-two', taskId: 'task-4', leaseId: 'lease-4' }
    ]
  }])
})

it('projects offline, reclaim and replacement from successive leases on one task', () => {
  const first = lease('lease-1', 'worker-a', 'active', 'task-1', '2026-11-29T00:00:00Z')
  const offline = { ...first, presence: 'offline' }
  const reclaimed = lease('lease-2', 'worker-a', 'active', 'task-1', '2026-11-29T00:01:00Z')
  const replacement = lease('lease-3', 'worker-b', 'active', 'task-1', '2026-11-29T00:02:00Z')

  const disconnected = projectOfficeFloor([mission('mission-1', 'running', [offline])])
  expect(disconnected.desks.map(desk => [desk.workerId, desk.status])).toEqual([['worker-a', 'offline']])

  const recovered = projectOfficeFloor([mission('mission-1', 'running', [
    { ...offline, status: 'expired' }, reclaimed
  ])])

  expect(recovered.desks.map(desk => [desk.workerId, desk.status])).toEqual([['worker-a', 'active']])
  expect(recovered.handoffs.map(handoff => handoff.kind)).toEqual(['reclaimed'])

  const replaced = projectOfficeFloor([mission('mission-1', 'running', [
    { ...offline, status: 'expired' }, { ...reclaimed, status: 'expired', presence: 'offline' }, replacement
  ])])

  expect(replaced.desks.map(desk => [desk.workerId, desk.status])).toEqual([['worker-b', 'active']])
  expect(replaced.handoffs).toMatchObject([{
    fromWorkerId: 'worker-a', toWorkerId: 'worker-b', taskId: 'task-1', kind: 'replaced'
  }])
})

it('counts only task reclaims following an expired lease, including historical recoveries', () => {
  const attempts = [
    lease('first', 'worker-a', 'expired', 'task-1', '2026-11-29T00:00:00Z'),
    lease('second', 'worker-a', 'expired', 'task-1', '2026-11-29T00:01:00Z'),
    lease('third', 'worker-b', 'active', 'task-1', '2026-11-29T00:02:00Z'),
    lease('other', 'worker-c', 'active', 'task-2', '2026-11-29T00:03:00Z')
  ]

  expect(countTaskLeaseRecoveries(attempts, 'task-1')).toBe(2)
  expect(countTaskLeaseRecoveries(attempts, 'task-2')).toBe(0)
  expect(countTaskLeaseRecoveries([lease('only', 'worker-a', 'expired', 'task-1')], 'task-1')).toBe(0)
  expect(countTaskLeaseRecoveries([
    lease('released', 'worker-a', 'released', 'task-1', '2026-11-29T00:00:00Z'),
    lease('new', 'worker-b', 'active', 'task-1', '2026-11-29T00:01:00Z')
  ], 'task-1')).toBe(0)
})
