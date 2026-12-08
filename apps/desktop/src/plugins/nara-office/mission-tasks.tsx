import { useState } from 'react'

import type { MissionRow } from './api'
import type { OfficeAssignment, OfficeDesk } from './floor'
import { useOfficeText } from './i18n'

interface MissionTasksProps {
  mission: MissionRow
  desks: OfficeDesk[]
  onSelect: (assignment: OfficeAssignment & { workerId: string }) => void
  onReassign: (taskId: string, profile: string, expectedAssignee: null | string) => void
  profiles: string[]
  busy: boolean
  statusText: (status: string) => string
}

/** Task rows and worker links come from the same canonical Office projection. */
export function MissionTasks({ mission, desks, onSelect, onReassign, profiles, busy, statusText }: MissionTasksProps) {
  const t = useOfficeText()
  const [choices, setChoices] = useState<Record<string, string>>({})
  const assigned = new Map<string, OfficeAssignment & { workerId: string }>()

  for (const desk of desks) {
    for (const assignment of desk.assignments) {
      if (assignment.missionId === mission.mission_id) {
        assigned.set(assignment.taskId, { ...assignment, workerId: desk.workerId })
      }
    }
  }

  return <section aria-label={t('missionTaskList', mission.mission_id)} className="office-task-board">
    <h3>{t('taskBoard')}</h3>
    {mission.tasks.length === 0 ? <p>{t('noMissionTasks')}</p> : <ol>
      {mission.tasks.map(task => {
        const worker = assigned.get(task.task_id)

        const historical = mission.workers.filter(lease => lease.task_id === task.task_id
          && lease.worker_id && lease.lease_id.startsWith(`kanban:${task.task_id}:`)
          && lease.lease_id !== worker?.leaseId)

        return <li key={task.task_id}>
          {task.title && <strong>{task.title}</strong>}
          <code>{task.task_id}</code>
          <span className="office-task-status" data-status={task.status}>{statusText(task.status)}</span>
          {!!task.parents?.length && <span className="office-task-parents">{t('taskDependsOn', task.parents.join(', '))}</span>}
          {worker && <button onClick={() => onSelect(worker)} type="button">
            {t('openTaskWorker', worker.workerId, task.task_id)}
          </button>}
          {historical.length > 0 && <details className="office-task-history">
            <summary>{t('pastWorkerRuns', historical.length)}</summary>
            <ul>{historical.map(lease => <li key={lease.lease_id}>
              <button onClick={() => onSelect({ missionId: mission.mission_id, taskId: task.task_id,
                leaseId: lease.lease_id, workerId: lease.worker_id })} type="button">
                {t('openTaskWorker', lease.worker_id, task.task_id)} · {lease.status}
              </button>
            </li>)}</ul>
          </details>}
          {task.assignment?.reassignable && profiles.length > 0 && <div className="office-task-reassign">
            <span>{t('assignedProfile', task.assignment.assignee ?? t('unassignedWorker'))}</span>
            <select aria-label={t('newProfile', task.task_id)} disabled={busy}
              onChange={event => setChoices(current => ({ ...current, [task.task_id]: event.target.value }))}
              value={choices[task.task_id] ?? ''}>
              <option value="">{t('chooseProfile')}</option>
              {profiles.filter(profile => profile !== task.assignment?.assignee).map(profile =>
                <option key={profile} value={profile}>{profile}</option>)}
            </select>
            <button disabled={busy || !choices[task.task_id]}
              onClick={() => {
                onReassign(task.task_id, choices[task.task_id], task.assignment?.assignee ?? null)
                setChoices(current => ({ ...current, [task.task_id]: '' }))
              }} type="button">{t('reassignTask')}</button>
          </div>}
        </li>
      })}
    </ol>}
  </section>
}
