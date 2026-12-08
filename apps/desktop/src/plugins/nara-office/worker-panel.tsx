import { randomUuid, useQuery, useQueryClient } from '@nara/plugin-sdk'
import { useState } from 'react'

import { OfficeActivityStatus, OfficeToolDescription } from './activity'
import { fetchArtifactPreview, fetchWorkerDetail, type MissionRow, type OfficeRest, postOfficeWorkerMessage, type WorkerDetail } from './api'
import { countTaskLeaseRecoveries, type OfficeAssignment } from './floor'
import { useOfficeText } from './i18n'

const RESUMABLE = new Set(['planned', 'waiting'])
const CANCELLABLE = new Set(['draft', 'planned', 'running', 'waiting', 'needs_input'])

interface WorkerPanelProps {
  assignment: OfficeAssignment & { workerId: string }
  assignments: OfficeAssignment[]
  busy: boolean
  connection: null | string
  mission: MissionRow | undefined
  onAction: (mission: MissionRow, action: 'cancel' | 'resume') => Promise<void>
  onStop: (missionId: string, leaseId: string, runId: number) => Promise<void>
  onClose: () => void
  onSelect: (assignment: OfficeAssignment) => void
  profile: string
  rest: OfficeRest
}

function time(value: null | string | undefined): string {
  if (!value) {return '—'}
  const date = new Date(value)

  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString()
}

function MissionActions({ mission, busy, onAction }: Pick<WorkerPanelProps, 'mission' | 'busy' | 'onAction'>) {
  const t = useOfficeText()

  if (!mission) {return null}

  return <div className="office-worker-mission-actions"><strong>{t('missionActions')}</strong>
    {RESUMABLE.has(mission.status) && <button disabled={busy} onClick={() => void onAction(mission, 'resume')} type="button">{t('resumeMission')}</button>}
    {CANCELLABLE.has(mission.status) && <button disabled={busy} onClick={() => void onAction(mission, 'cancel')} type="button">{t('cancelMission')}</button>}
    {!RESUMABLE.has(mission.status) && !CANCELLABLE.has(mission.status) && <span>{t('noMissionActions')}</span>}
  </div>
}

function ArtifactText({ rest, connection, profile, assignment, artifactId }: {
  rest: OfficeRest; connection: null | string; profile: string; assignment: OfficeAssignment; artifactId: string
}) {
  const t = useOfficeText()

  const { data, error, isPending } = useQuery({
    queryFn: () => fetchArtifactPreview(rest, assignment.missionId, assignment.leaseId, artifactId),
    queryKey: ['nara-office-artifact', connection ?? 'local', profile, assignment.missionId, assignment.leaseId, artifactId]
  })

  if (isPending) {return <p role="status">{t('pending')}</p>}

  if (error || !data) {return <p role="alert">{t('previewUnavailable')}</p>}

  return <pre className="office-worker-preview">{data.content}</pre>
}

function TaskTurnLog({ activity, artifacts, assignment, connection, profile, rest }: {
  activity: WorkerDetail['activity']; artifacts: WorkerDetail['artifacts']; assignment: OfficeAssignment
  connection: null | string; profile: string; rest: OfficeRest
}) {
  const t = useOfficeText()
  const [selectedPreview, setSelectedPreview] = useState<null | string>(null)
  const turns = new Map<string, WorkerDetail['activity']>()

  for (const event of activity) {
    const key = event.turn_id ?? ''
    turns.set(key, [...(turns.get(key) ?? []), event])
  }

  return <>{[...turns].map(([turnId, events]) => <details className="office-worker-turn" key={turnId}>
    <summary>{turnId ? t('turnLabel', turnId) : t('turnUnknown')} · {t('toolCount', events.length)}</summary>
    <ol>{events.map(item => <li key={item.event_id}><details>
      <summary><OfficeToolDescription tool={item.tool} /> · <OfficeActivityStatus event={item} /></summary>
      <time dateTime={item.occurred_at}>{time(item.occurred_at)}</time>
      {(item.artifact_ids ?? []).map(id => {
        const artifact = artifacts.find(candidate => candidate.id === id)

        return artifact?.preview_id && <div key={id}>
          <button onClick={() => setSelectedPreview(artifact.preview_id)} type="button">{t('viewArtifact')}</button>
          {selectedPreview === artifact.preview_id && <ArtifactText artifactId={artifact.preview_id} assignment={assignment} connection={connection} profile={profile} rest={rest} />}
        </div>
      })}
    </details></li>)}</ol>
  </details>)}</>
}

function FailedApiAttempts({ count }: { count?: null | number }) {
  const t = useOfficeText()

  return count == null ? null : <p>{t('apiFailedAttempts', count)}</p>
}

function WorkerEvidence({ evidence, assignment, connection, profile, rest }: {
  evidence: WorkerDetail['worker_evidence']; assignment: OfficeAssignment
  connection: null | string; profile: string; rest: OfficeRest
}) {
  const t = useOfficeText()
  const [selectedPreview, setSelectedPreview] = useState<null | string>(null)

  if (!evidence) {return <p className="office-worker-scope">{t('workerEvidenceUnavailable')}</p>}

  return <>
    <p className="office-worker-scope">{t('workerEvidenceVerified')}</p>
    <div className="office-worker-evidence">
      <section><h3>{t('workerUsage')}</h3>
        <p>{t('llmCalls', evidence.usage?.llm_calls ?? 0)} · {t('inputTokens')}: {evidence.usage?.input_tokens ?? t('unknownValue')} · {t('outputTokens')}: {evidence.usage?.output_tokens ?? t('unknownValue')}</p>
        <p>{t('workerCostLabel')}: {evidence.usage?.cost_usd == null ? t('unknownValue') : `$${evidence.usage.cost_usd.toFixed(4)}`}
          {(evidence.usage?.unknown_cost_calls ?? 0) > 0 && ` · ${t('unknownCostCalls', evidence.usage!.unknown_cost_calls)}`}</p>
        <p>{t('apiRetryAttempts', evidence.api_retry_attempts)}</p>
        <FailedApiAttempts count={evidence.api_failed_attempts} />
      </section>
      <section><h3>{t('workerLogs')}</h3>
        {evidence.activity.length === 0 ? <p>{t('noActivity')}</p> :
          <TaskTurnLog activity={evidence.activity} artifacts={evidence.artifacts} assignment={assignment} connection={connection} profile={profile} rest={rest} />}
      </section>
      <section><h3>{t('workerArtifacts', evidence.artifact_count)}</h3>
        {evidence.artifacts.length === 0 ? <p>{t('noArtifacts')}</p> : <ol>{evidence.artifacts.map(item => <li key={item.id}>
          <strong>{item.media_type}</strong> · {item.size_bytes ?? t('unknownValue')} {t('bytes')} · {item.id}
          {item.preview_id && <button onClick={() => setSelectedPreview(item.preview_id)} type="button">{t('viewArtifact')}</button>}
        </li>)}</ol>}
        {selectedPreview && <ArtifactText artifactId={selectedPreview} assignment={assignment} connection={connection} profile={profile} rest={rest} />}
      </section>
    </div>
  </>
}

function WorkerStopAction({ assignment, busy, mission, onStop, presence }: Pick<WorkerPanelProps, 'assignment' | 'busy' | 'mission' | 'onStop'> & { presence: string }) {
  const t = useOfficeText()
  const task = mission?.tasks.find(item => item.task_id === assignment.taskId)
  const runId = task?.assignment?.current_run_id

  if (!runId || mission?.mission_id !== assignment.missionId || task.assignment?.status !== 'running'
      || assignment.leaseId !== `kanban:${assignment.taskId}:${runId}` || !['active', 'claimed'].includes(presence)) {
    return null
  }

  return <button disabled={busy} onClick={() => void onStop(assignment.missionId, assignment.leaseId, runId)} type="button">{t('stopWorker')}</button>
}

function WorkerConversation({ assignment, connection, data, profile, rest }: {
  assignment: OfficeAssignment; connection: null | string; data: WorkerDetail; profile: string; rest: OfficeRest
}) {
  const t = useOfficeText()
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState('')
  const [requestId, setRequestId] = useState<null | string>(null)
  const [sending, setSending] = useState(false)
  const [notice, setNotice] = useState('')
  const prefix = `kanban:${data.task.task_id}:`
  const runText = data.lease.lease_id.startsWith(prefix) ? data.lease.lease_id.slice(prefix.length) : ''
  const runId = Number(runText)

  const canSend = data.conversation_available && Number.isSafeInteger(runId) && runId > 0
    && ['running', 'waiting'].includes(data.mission.status)
    && ['active', 'claimed'].includes(data.lease.presence)

  const send = async () => {
    if (!canSend || !draft.trim() || sending) {return}
    const key = requestId ?? randomUuid()
    setRequestId(key)
    setSending(true)
    setNotice('')

    try {
      await postOfficeWorkerMessage(rest, assignment.missionId, assignment.leaseId, runId, key, draft.trim())
      setDraft('')
      setRequestId(null)
      setNotice(t('messageRecorded'))
      await queryClient.invalidateQueries({ queryKey: ['nara-office-worker', connection ?? 'local', profile,
        assignment.missionId, assignment.leaseId] })
    } catch (error) {
      setNotice(t('messageFailed', error instanceof Error ? error.message : String(error)))
    } finally {
      setSending(false)
    }
  }

  return <section aria-label={t('workerConversation')} className="office-worker-conversation">
    <h3>{t('workerConversation')}</h3>
    {!data.conversation_available ? <p>{t('conversationUnavailable')}</p> : <>
      {data.conversation?.length ? <ol>{data.conversation.map(message =>
        <li key={message.id}><strong>{message.role === 'operator' ? t('you') : data.lease.worker_id}</strong>
          <small> · {time(message.created_at)}{message.role === 'operator'
            ? ` · ${t(message.delivery === 'accepted' ? 'messageAccepted' : 'messageAwaiting')}` : ''}</small>
          <p>{message.body}</p></li>)}</ol>
        : <p>{t('noConversation')}</p>}
      {canSend ? <form onSubmit={event => {event.preventDefault(); void send()}}>
        <textarea aria-label={t('messageWorker')} maxLength={2000} onChange={event => {
          setDraft(event.target.value)
          setRequestId(null)
        }} value={draft} />
        <button disabled={sending || !draft.trim()} type="submit">{t('sendMessage')}</button>
      </form> : <p>{t('messageClosed')}</p>}
    </>}
    {notice && <p role="status">{notice}</p>}
  </section>
}


export function WorkerPanel({ assignment, assignments, busy, connection, mission, onAction, onStop, onClose, onSelect, profile, rest }: WorkerPanelProps) {
  const t = useOfficeText()
  const [selectedPreview, setSelectedPreview] = useState<null | string>(null)

  const { data, error, isPending } = useQuery({
    queryFn: () => fetchWorkerDetail(rest, assignment.missionId, assignment.leaseId),
    queryKey: ['nara-office-worker', connection ?? 'local', profile, assignment.missionId, assignment.leaseId],
    refetchInterval: 3_000
  })

  return <section aria-label={t('workerDetails')} className="office-worker-panel">
    <div className="office-worker-panel-head">
      <div><h2>{assignment.workerId}</h2><small>{t('workerDetails')}</small></div>
      <button onClick={onClose} type="button">{t('closeDetails')}</button>
    </div>
    {assignments.length > 1 && <div aria-label={t('assignedTasks')} className="office-worker-assignments">
      {assignments.map(item => <button aria-pressed={item.leaseId === assignment.leaseId} key={item.leaseId}
        onClick={() => onSelect(item)} type="button">{item.taskId}</button>)}
    </div>}
    {isPending && !data && <p role="status">{t('pending')}</p>}
    {error && <p role="alert">{t('detailUnavailable')}</p>}
    {data && <>
      <div className="office-worker-facts">
        <div><span>{t('missionLabel')}</span><strong>{data.mission.mission_id}</strong></div>
        <div><span>{t('taskLabel')}</span><strong>{data.task.task_id} · {data.task.status}</strong></div>
        <div><span>{t('leaseLabel')}</span><strong>{data.lease.presence}</strong></div>
        <div><span>{t('modelLabel')}</span><strong>{[data.lease.provider, data.lease.model].filter(Boolean).join(' · ') || t('unknownValue')}</strong></div>
        <div><span>{t('claimedAt')}</span><strong>{time(data.lease.claimed_at)}</strong></div>
        <div><span>{t('heartbeatAt')}</span><strong>{time(data.lease.heartbeat_at)}</strong></div>
        <div><span>{t('leaseExpires')}</span><strong>{time(data.lease.expires_at)}</strong></div>
        <div><span>{t('contextGrant')}</span><strong>{data.task.context_grant
          ? t('contextRecorded', data.task.context_grant.sha256.slice(0, 12), data.task.context_grant.size_bytes)
          : t('contextUnavailable')}</strong></div>
      </div>
      <p className="office-worker-scope">{t('missionOfficeActions', data.mission.office_action_count)}</p>
      {mission?.mission_id === assignment.missionId && <p className="office-worker-scope">
        {t('taskLeaseRecoveries', countTaskLeaseRecoveries(mission.workers, data.task.task_id))}
      </p>}
      <WorkerEvidence assignment={assignment} connection={connection} evidence={data.worker_evidence} profile={profile} rest={rest} />
      <WorkerConversation assignment={assignment} connection={connection} data={data}
        key={assignment.leaseId} profile={profile} rest={rest} />
      <p className="office-worker-scope">{t('taskEvidenceScope')}</p>
      <WorkerStopAction assignment={assignment} busy={busy} mission={mission} onStop={onStop} presence={data.lease.presence} />
      <div className="office-worker-evidence">
        <section><h3>{t('taskUsage')}</h3>
          {!data.ledger_available || !data.usage ? <p>{t('usageUnavailable')}</p> : <>
            <p>{t('llmCalls', data.usage.llm_calls)} · {t('inputTokens')}: {data.usage.input_tokens ?? t('unknownValue')} · {t('outputTokens')}: {data.usage.output_tokens ?? t('unknownValue')}</p>
            <p>{t('costLabel')}: {data.usage.cost_usd === null ? t('unknownValue') : `$${data.usage.cost_usd.toFixed(4)}`}
              {data.usage.unknown_cost_calls > 0 && ` · ${t('unknownCostCalls', data.usage.unknown_cost_calls)}`}</p>
            <p>{t('apiRetryAttempts', data.api_retry_attempts)}</p>
          </>}
          <FailedApiAttempts count={data.api_failed_attempts} />
        </section>
        <section><h3>{t('taskLogs')}</h3>
          {!data.ledger_available ? <p>{t('activityUnavailable')}</p> : data.activity.length === 0 ? <p>{t('noActivity')}</p> :
            <TaskTurnLog activity={data.activity} artifacts={data.artifacts} assignment={assignment} connection={connection} profile={profile} rest={rest} />}
        </section>
        <section><h3>{t('taskReceipts', data.receipt_count)}</h3>
          {data.receipts.length === 0 ? <p>{t('noReceipts')}</p> : <ol>{data.receipts.map(item => <li key={item.id}><strong>{item.tool}</strong> · {item.effect_status} · {time(item.attempted_at)} · {t('artifactCount', item.artifact_count)}</li>)}</ol>}
        </section>
        <section><h3>{t('taskArtifacts', data.artifact_count)}</h3>
          {data.artifacts.length === 0 ? <p>{t('noArtifacts')}</p> : <ol>{data.artifacts.map(item => <li key={item.id}>
            <strong>{item.media_type}</strong> · {item.size_bytes ?? t('unknownValue')} {t('bytes')} · {item.id}
            {item.preview_id ? <button onClick={() => setSelectedPreview(item.preview_id)} type="button">{t('viewArtifact')}</button> : <span> · {t('previewUnavailable')}</span>}
          </li>)}</ol>}
          {selectedPreview && <ArtifactText artifactId={selectedPreview} assignment={assignment} connection={connection} profile={profile} rest={rest} />}
        </section>
      </div>
      <MissionActions busy={busy} mission={mission} onAction={onAction} />
    </>}
  </section>
}
