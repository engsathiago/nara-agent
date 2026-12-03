import type { MissionRow } from './api'

const LIVE_MISSIONS = new Set(['running', 'waiting', 'needs_input', 'verifying'])
const PRESENT_LEASES = new Set(['claimed', 'active', 'offline'])

type Lease = MissionRow['workers'][number]
type DeskEntry = { desk: OfficeDesk; missions: Set<string>; tasks: Set<string> }

/** Count new task claims after an expired lease; these are not tool or model retries. */
export function countTaskLeaseRecoveries(leases: Lease[], taskId: string): number {
  const attempts = leases.filter(lease => lease.task_id === taskId)
    .sort((a, b) => a.claimed_at.localeCompare(b.claimed_at) || a.lease_id.localeCompare(b.lease_id))

  let recoveries = 0

  for (let index = 1; index < attempts.length; index += 1) {
    if (attempts[index - 1].status === 'expired') {recoveries += 1}
  }

  return recoveries
}

export interface OfficeAssignment { missionId: string; taskId: string; leaseId: string }

export interface OfficeDesk {
  workerId: string
  status: string
  taskCount: number
  missionCount: number
  model: string
  provider: string
  assignments: OfficeAssignment[]
}

export interface OfficeHandoff {
  missionId: string
  taskId: string
  fromWorkerId: string
  toWorkerId: string
  kind: 'reclaimed' | 'replaced'
  claimedAt: string
}

export interface OfficeFloor {
  missionCount: number
  desks: OfficeDesk[]
  handoffs: OfficeHandoff[]
}

function recordDesk(byWorker: Map<string, DeskEntry>, missionId: string, taskId: string, lease: Lease, presence: string) {
  const workerId = lease.worker_id.trim()
  let entry = byWorker.get(workerId)

  if (!entry) {
    entry = {
      desk: {
        workerId, status: presence, taskCount: 0, missionCount: 0,
        model: lease.model ?? '', provider: lease.provider ?? '', assignments: []
      },
      missions: new Set(), tasks: new Set()
    }
    byWorker.set(workerId, entry)
  }

  entry.missions.add(missionId)
  entry.tasks.add(`${missionId}\0${taskId}`)
  entry.desk.assignments.push({ missionId, taskId, leaseId: lease.lease_id })

  if (presence === 'active' || (presence === 'claimed' && entry.desk.status === 'offline')) {
    entry.desk.status = presence
  }

  if (lease.model) {entry.desk.model = lease.model}

  if (lease.provider) {entry.desk.provider = lease.provider}
}

/** A floor is a projection of current mission/lease state, never a separate roster. */
export function projectOfficeFloor(missions: MissionRow[]): OfficeFloor {
  const live = missions.filter(mission => LIVE_MISSIONS.has(mission.status))
  const byWorker = new Map<string, DeskEntry>()
  const handoffs: OfficeHandoff[] = []

  for (const mission of live) {
    const byTask = new Map<string, Lease[]>()

    for (const lease of mission.workers) {
      if (lease.task_id && lease.worker_id) {
        const taskLeases = byTask.get(lease.task_id) ?? []

        taskLeases.push(lease)
        byTask.set(lease.task_id, taskLeases)
      }
    }

    for (const [taskId, leases] of byTask) {
      leases.sort((a, b) => (a.claimed_at || '').localeCompare(b.claimed_at || '') || a.lease_id.localeCompare(b.lease_id))
      const latest = leases.at(-1)!
      const presence = latest.presence || (latest.status === 'expired' ? 'offline' : latest.status)
      const workerId = latest.worker_id.trim()

      if (workerId && PRESENT_LEASES.has(presence)) {
        recordDesk(byWorker, mission.mission_id, taskId, latest, presence)
      }

      const previous = leases.at(-2)

      if (previous && previous.presence === 'offline' && ['active', 'claimed'].includes(presence)) {
        handoffs.push({
          missionId: mission.mission_id, taskId,
          fromWorkerId: previous.worker_id, toWorkerId: latest.worker_id,
          kind: previous.worker_id === latest.worker_id ? 'reclaimed' : 'replaced',
          claimedAt: latest.claimed_at
        })
      }
    }
  }

  const desks = [...byWorker.values()].map(({ desk, missions: ownedMissions, tasks }) => ({
    ...desk, taskCount: tasks.size, missionCount: ownedMissions.size
  }))

  handoffs.sort((a, b) => b.claimedAt.localeCompare(a.claimedAt) || b.taskId.localeCompare(a.taskId))

  return { missionCount: live.length, desks, handoffs: handoffs.slice(0, 6) }
}
