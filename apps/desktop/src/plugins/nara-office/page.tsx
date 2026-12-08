import './office.css'

import { host, randomUuid, useQuery, useQueryClient, useValue } from '@nara/plugin-sdk'
import { useState } from 'react'

import { OfficeActivityStatus, OfficeToolDescription } from './activity'
import { applyOfficeAction, fetchOffice, type MissionRow, officeKey, type OfficeRest, reassignOfficeTask, stopOfficeWorker } from './api'
import { type OfficeAssignment, type OfficeDesk, type OfficeFloor, projectOfficeFloor } from './floor'
import { useOfficeText } from './i18n'
import { MissionTasks } from './mission-tasks'
import { WorkerPanel } from './worker-panel'

const RESUMABLE = new Set(['planned', 'waiting', 'paused'])
const PAUSABLE = new Set(['planned', 'running', 'waiting'])
const CANCELLABLE = new Set(['draft', 'planned', 'running', 'waiting', 'paused', 'needs_input'])

const STATUS_KEYS: Record<string, string> = {
  draft: 'statusDraft', planned: 'statusPlanned', running: 'statusRunning', waiting: 'statusWaiting',
  paused: 'statusPaused',
  needs_input: 'statusNeedsInput', verifying: 'statusVerifying', completed: 'statusCompleted',
  failed: 'statusFailed', cancelled: 'statusCancelled', pending: 'statusPending',
  ok: 'statusOk', unknown: 'statusUnknown', todo: 'statusTodo', active: 'statusTaskActive',
  done: 'statusTaskDone', blocked: 'statusTaskBlocked', timeout: 'statusTaskTimeout',
  incomplete: 'statusTaskIncomplete'
}

function errorText(error: unknown): string {
  const message = error instanceof Error ? error.message : String(error)
  const json = message.indexOf('{')

  if (json !== -1) {
    try {
      const detail = (JSON.parse(message.slice(json)) as { detail?: string }).detail

      if (detail) {
        return detail
      }
    } catch {
      // The gateway returned plain text.
    }
  }

  return message
}

function OfficeFloorView({ floor, onSelect }: { floor: OfficeFloor; onSelect: (desk: OfficeDesk) => void }) {
  const t = useOfficeText()

  return <section aria-label={t('liveOffice')} className="office-floor">
    <div className="office-floor-heading"><h2>{t('liveOffice')}</h2><span>{t('floorSource')}</span></div>
    <div className="office-floor-room">
      <div className="office-floor-zone office-floor-zone-lead">
        <h3>{t('leadZone')}</h3>
        <div className="office-floor-desk office-floor-leader">
          <span aria-hidden="true" className="office-floor-avatar">N</span>
          <div><strong>Nara</strong><small>{t('liveMissionCount', floor.missionCount)}</small></div>
        </div>
      </div>
      <div className="office-floor-zone office-floor-zone-work">
        <h3>{t('workZone')}</h3>
        <div className="office-floor-worker-grid">
          {floor.desks.map(desk => <button className={`office-floor-desk office-floor-desk-${desk.status}`} key={desk.workerId} onClick={() => onSelect(desk)} type="button">
            <span aria-hidden="true" className="office-floor-avatar">{desk.workerId.slice(0, 1).toUpperCase()}</span>
            <div>
              <strong>{desk.workerId}</strong>
              <small>{t('workerTasks', desk.taskCount, desk.missionCount)}</small>
              {(desk.model || desk.provider) && <small>{[desk.provider, desk.model].filter(Boolean).join(' · ')}</small>}
            </div>
            <span className={`office-floor-presence office-floor-presence-${desk.status}`}>{t(desk.status === 'offline' ? 'offline' : desk.status === 'active' ? 'working' : 'claimed')}</span>
          </button>)}
          {floor.desks.length === 0 && <p className="office-floor-empty">{t('noActiveWorkers')}</p>}
        </div>
      </div>
    </div>
    {floor.handoffs.length > 0 && <div className="office-floor-handoffs">
      <h3>{t('recentHandoffs')}</h3>
      <ol>{floor.handoffs.map(handoff => <li key={`${handoff.missionId}\0${handoff.taskId}\0${handoff.claimedAt}`}>
        {handoff.kind === 'reclaimed'
          ? t('handoffReclaimed', handoff.toWorkerId, handoff.taskId)
          : t('handoffReplaced', handoff.fromWorkerId, handoff.toWorkerId, handoff.taskId)}
      </li>)}</ol>
    </div>}
  </section>
}

function OfficeView({ connection, profile, rest }: { connection: null | string; profile: string; rest: OfficeRest }) {
  const t = useOfficeText()
  const queryClient = useQueryClient()
  const key = officeKey(connection, profile)

  const { data, error, isPending } = useQuery({
    queryFn: () => fetchOffice(rest),
    queryKey: key,
    refetchInterval: 3_000
  })

  const [busyId, setBusyId] = useState<null | string>(null)
  const [notice, setNotice] = useState('')
  const [selected, setSelected] = useState<null | (OfficeAssignment & { workerId: string })>(null)
  const statusText = (status: string) => t(STATUS_KEYS[status] ?? status)
  const floor = projectOfficeFloor(data?.missions ?? [])

  const act = async (mission: MissionRow, action: 'cancel' | 'pause' | 'resume') => {
    if (busyId !== null) {
      return
    }

    if (action === 'cancel' && !window.confirm(t('cancelConfirm', mission.mission_id, mission.unresolved_effect_count))) {
      return
    }

    setBusyId(mission.mission_id)
    setNotice('')

    try {
      const result = await applyOfficeAction(rest, mission, action, randomUuid())
      setNotice(`${t('actionDone', mission.mission_id, statusText(result.mission.status))}${result.effect_warning ? ` · ${t('unresolved', result.mission.unresolved_effect_count)}` : ''}`)
    } catch (failure) {
      setNotice(t('actionFailed', errorText(failure)))
    } finally {
      await queryClient.invalidateQueries({ queryKey: key })
      setBusyId(null)
    }
  }

  const reassign = async (mission: MissionRow, taskId: string, targetProfile: string, expectedAssignee: null | string) => {
    if (busyId !== null) {return}
    setBusyId(taskId)
    setNotice('')

    try {
      await reassignOfficeTask(rest, mission.mission_id, taskId, targetProfile, expectedAssignee)
      setNotice(t('reassignedTask', taskId, targetProfile))
    } catch (failure) {
      setNotice(t('actionFailed', errorText(failure)))
    } finally {
      await queryClient.invalidateQueries({ queryKey: key })
      setBusyId(null)
    }
  }

  const stopWorker = async (missionId: string, leaseId: string, runId: number) => {
    if (busyId !== null || !window.confirm(t('stopWorkerConfirm', leaseId))) {return}
    setBusyId(leaseId)
    setNotice('')

    try {
      const result = await stopOfficeWorker(rest, missionId, leaseId, runId)
      setNotice(t(result.terminated ? 'workerStopped' : 'workerStopPending', result.task_id))
    } catch (failure) {
      setNotice(t('actionFailed', errorText(failure)))
    } finally {
      await queryClient.invalidateQueries({ queryKey: key })
      setBusyId(null)
    }
  }

  return (
    <div className="nara-office-native">
      <header>
        <div><h1>{t('title')}</h1><p>{t('subtitle')}</p></div>
        <span>{t('updated')}</span>
      </header>
      {notice && <p aria-live="polite" className="office-notice">{notice}</p>}
      {error && <div className="office-error" role="alert">{t('unavailable')} {errorText(error)} <button onClick={() => void queryClient.invalidateQueries({ queryKey: key })} type="button">{t('retry')}</button></div>}
      {isPending && !data && <p className="office-empty">{t('pending')}</p>}
      {data && <>
        <div aria-label={t('missions')} className="office-summary">
          {([['missions', data.summary.missions], ['active', data.summary.active], ['workers', data.summary.workers], ['artifacts', data.summary.artifacts]] as const).map(([name, value]) =>
            <div key={name}><strong>{value}</strong><span>{t(name)}</span></div>)}
          <div><strong>{data.tool_failures_available ? data.tool_failures.count : t('unknownValue')}</strong><span>{t('failedToolCalls')}</span></div>
        </div>
        <OfficeFloorView floor={floor} onSelect={desk => {
          const first = desk.assignments[0]

          if (first) {setSelected({ ...first, workerId: desk.workerId })}
        }} />
        {selected && <WorkerPanel
          assignment={selected}
          assignments={floor.desks.find(desk => desk.workerId === selected.workerId)?.assignments ?? [selected]}
          busy={busyId !== null}
          connection={connection}
          key={`${selected.missionId}\0${selected.leaseId}`}
          mission={data.missions.find(row => row.mission_id === selected.missionId)}
          onAction={act}
          onClose={() => setSelected(null)}
          onSelect={assignment => setSelected({ ...assignment, workerId: selected.workerId })}
          onStop={stopWorker}
          profile={profile}
          rest={rest}
        />}
        <section aria-label={t('missions')} className="office-missions">
          {data.missions.length === 0 && <p className="office-empty">{t('noMissions')}</p>}
          {data.missions.map(mission => <article className="office-mission" key={mission.mission_id}>
            <div className="office-mission-head"><div><small>{mission.mission_id}</small><h2>{mission.objective}</h2></div><span className="office-status">{statusText(mission.status)}</span></div>
            <div className="office-meta"><span>{t('tasks', mission.tasks.length)}</span><span>{mission.artifact_count} {t('artifacts')}</span></div>
            {mission.worker_budget_usd != null && <p className="office-worker-budget">
              {t('workerBudget', mission.worker_budget_usd)}<br />
              {mission.request_cost_ledger?.state === 'available' &&
                mission.request_cost_ledger.reserved_usd != null && mission.request_cost_ledger.remaining_usd != null
                ? t('workerBudgetReserved', mission.request_cost_ledger.reserved_usd, mission.request_cost_ledger.remaining_usd)
                : t(mission.request_cost_ledger?.state === 'not_open' ? 'workerBudgetNotOpen'
                  : mission.request_cost_ledger?.state === 'mismatch' ? 'workerBudgetMismatch'
                  : 'workerBudgetUnavailable')}
            </p>}
            <MissionTasks busy={busyId !== null} desks={floor.desks} mission={mission}
              onReassign={(taskId, targetProfile, expectedAssignee) => void reassign(mission, taskId, targetProfile, expectedAssignee)}
              onSelect={setSelected} profiles={data.operator_profiles ?? []} statusText={statusText} />
            {mission.unresolved_effect_count > 0 && <p className="office-warning">{t('unresolved', mission.unresolved_effect_count)}</p>}
            <div className="office-actions">
              {RESUMABLE.has(mission.status) && <button disabled={busyId !== null} onClick={() => void act(mission, 'resume')} type="button">{t('resume')}</button>}
              {PAUSABLE.has(mission.status) && mission.pause_supported !== false && <button disabled={busyId !== null} onClick={() => void act(mission, 'pause')} type="button">{t('pause')}</button>}
              {CANCELLABLE.has(mission.status) && <button disabled={busyId !== null} onClick={() => void act(mission, 'cancel')} type="button">{t('cancel')}</button>}
            </div>
          </article>)}
        </section>
        <section aria-label={t('failedToolCalls')} className="office-activity">
          <h2>{t('failedToolCalls')}</h2>
          {!data.tool_failures_available ? <p className="office-activity-empty" role="status">{t('failuresUnavailable')}</p> :
            data.tool_failures.recent.length === 0 ? <p className="office-activity-empty">{t('noFailedToolCalls')}</p> :
            <ol>{data.tool_failures.recent.map(event => <li key={event.event_id}>
              <span aria-hidden="true" className="office-activity-dot office-activity-dot--failed" />
              <div className="office-activity-content">
                <OfficeToolDescription tool={event.tool} />
                <small>{event.mission_id}{event.task_id ? ` / ${event.task_id}` : ''}</small>
              </div>
              <time dateTime={event.occurred_at}>{new Date(event.occurred_at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}</time>
            </li>)}</ol>}
        </section>
        <section aria-label={t('recentActivity')} className="office-activity">
          <h2>{t('recentActivity')}</h2>
          {!data.activity_available ? <p className="office-activity-empty" role="status">{t('activityUnavailable')}</p> :
            data.activity.length === 0 ? <p className="office-activity-empty">{t('noActivity')}</p> :
            <ol>{data.activity.map(event => <li key={event.event_id}>
              <span aria-hidden="true" className={`office-activity-dot office-activity-dot--${event.status}`} />
              <div className="office-activity-content">
                <OfficeToolDescription tool={event.tool} />
                <OfficeActivityStatus event={event} />
                <small>{event.worker_id ?? t('unassignedWorker')} · {event.mission_id}{event.task_id ? ` / ${event.task_id}` : ''}</small>
              </div>
              <time dateTime={event.occurred_at}>{new Date(event.occurred_at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}</time>
            </li>)}</ol>}
        </section>
      </>}
    </div>
  )
}

export function OfficePage({ rest }: { rest: OfficeRest }) {
  const connection = useValue(host.state.connectionId)
  const profile = useValue(host.state.profile)

  // A scope change remounts local interaction state; query cache still keeps each gateway/profile separate.
  return <OfficeView connection={connection} key={`${connection ?? 'local'}\0${profile}`} profile={profile} rest={rest} />
}
