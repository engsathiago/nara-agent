import type { MissionRow } from './api'

const LIVE_MISSIONS = new Set(['running', 'waiting', 'needs_input', 'verifying'])
const PRESENT_LEASES = new Set(['claimed', 'active'])

export interface OfficeDesk {
  workerId: string
  status: string
  taskCount: number
  missionCount: number
  model: string
  provider: string
}

export interface OfficeFloor {
  missionCount: number
  desks: OfficeDesk[]
}

/** A floor is a projection of current mission/lease state, never a separate roster. */
export function projectOfficeFloor(missions: MissionRow[]): OfficeFloor {
  const live = missions.filter(mission => LIVE_MISSIONS.has(mission.status))

  const byWorker = new Map<string, {
    desk: OfficeDesk
    missions: Set<string>
    tasks: Set<string>
  }>()

  for (const mission of live) {
    for (const lease of mission.workers) {
      const workerId = typeof lease.worker_id === 'string' ? lease.worker_id.trim() : ''

      if (!workerId || !PRESENT_LEASES.has(lease.status)) {
        continue
      }

      let entry = byWorker.get(workerId)

      if (!entry) {
        entry = {
          desk: {
            workerId,
            status: lease.status,
            taskCount: 0,
            missionCount: 0,
            model: typeof lease.model === 'string' ? lease.model : '',
            provider: typeof lease.provider === 'string' ? lease.provider : ''
          },
          missions: new Set(),
          tasks: new Set()
        }
        byWorker.set(workerId, entry)
      }

      entry.missions.add(mission.mission_id)
      entry.tasks.add(`${mission.mission_id}\0${lease.task_id || lease.lease_id}`)

      if (lease.status === 'active') {
        entry.desk.status = 'active'
      }

      if (typeof lease.model === 'string' && lease.model) {
        entry.desk.model = lease.model
      }

      if (typeof lease.provider === 'string' && lease.provider) {
        entry.desk.provider = lease.provider
      }
    }
  }

  const desks = [...byWorker.values()].map(({ desk, missions: ownedMissions, tasks }) => ({
    ...desk,
    taskCount: tasks.size,
    missionCount: ownedMissions.size
  }))

  return { missionCount: live.length, desks }
}
