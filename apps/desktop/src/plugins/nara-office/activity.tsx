import type { OfficeActivity } from './api'
import { useOfficeText } from './i18n'

// Describe the recorded operation, not inferred intent or whether it is still running.
const TOOL_LABELS: Record<string, string> = {
  terminal: 'activityTerminal', execute_code: 'activityCode',
  read_file: 'activityRead', write_file: 'activityWrite', patch: 'activityEdit',
  search_files: 'activityFileSearch', web_search: 'activityWebSearch', web_extract: 'activityWebRead',
  browser_navigate: 'activityBrowser', browser_click: 'activityBrowser', browser_type: 'activityBrowser',
  browser_scroll: 'activityBrowser', browser_press: 'activityBrowser', browser_snapshot: 'activityBrowser',
  browser_console: 'activityBrowser', browser_get_images: 'activityBrowser',
  delegate_task: 'activityDelegation', memory: 'activityMemory', session_search: 'activityHistory',
  skill_view: 'activitySkillRead', skill_manage: 'activitySkillManage', skills_list: 'activitySkillRead',
  todo: 'activityPlan', cronjob: 'activitySchedule', process: 'activityProcess', send_message: 'activityMessage'
}

const STATUS_KEYS: Record<OfficeActivity['status'], string> = {
  cancelled: 'statusCancelled', failed: 'statusFailed', ok: 'statusOk',
  pending: 'statusPending', unknown: 'statusUnknown'
}

export function OfficeToolDescription({ tool }: { tool: string }) {
  const t = useOfficeText()
  const label = Object.hasOwn(TOOL_LABELS, tool) ? TOOL_LABELS[tool] : 'activityOther'

  return <span className="office-tool-description"><strong>{t(label)}</strong><code>{tool}</code></span>
}

export function OfficeActivityStatus({ event }: { event: Pick<OfficeActivity, 'kind' | 'status'> }) {
  const t = useOfficeText()
  const status = Object.hasOwn(STATUS_KEYS, event.status) ? STATUS_KEYS[event.status] : 'statusUnknown'

  return <span>{t(event.kind === 'tool.started' ? 'toolStarted' : 'toolFinished')} · {t(status)}</span>
}
