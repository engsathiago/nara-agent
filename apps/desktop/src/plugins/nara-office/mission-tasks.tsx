import type { MissionRow } from './api'
import type { OfficeAssignment, OfficeDesk } from './floor'
import { useOfficeText } from './i18n'

interface MissionTasksProps {
  mission: MissionRow
  desks: OfficeDesk[]
  onSelect: (assignment: OfficeAssignment & { workerId: string }) => void
  statusText: (status: string) => string
}

/** Task rows and worker links come from the same canonical Office projection. */
export function MissionTasks({ mission, desks, onSelect, statusText }: MissionTasksProps) {
  const t = useOfficeText()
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

        return <li key={task.task_id}>
          {task.title && <strong>{task.title}</strong>}
          <code>{task.task_id}</code>
          <span className="office-task-status" data-status={task.status}>{statusText(task.status)}</span>
          {!!task.parents?.length && <span className="office-task-parents">{t('taskDependsOn', task.parents.join(', '))}</span>}
          {worker && <button onClick={() => onSelect(worker)} type="button">
            {t('openTaskWorker', worker.workerId, task.task_id)}
          </button>}
        </li>
      })}
    </ol>}
  </section>
}
