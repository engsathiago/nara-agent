import { beforeEach, describe, expect, it, vi } from 'vitest'

const state = vi.hoisted(() => ({ profile: 'default', connection: 'local', sid: 'current-session' }))

const mocks = vi.hoisted(() => ({
  startVoice: vi.fn(),
  arm: vi.fn(),
  stop: vi.fn(),
  sound: vi.fn(),
  indicator: vi.fn(),
  notify: vi.fn(),
  ensure: vi.fn(),
  profileSession: vi.fn()
}))

vi.mock('@/lib/wake-indicator', () => ({ activateWakeIndicator: mocks.indicator }))
vi.mock('@/lib/wake-sound', () => ({ playWakeSound: mocks.sound }))
vi.mock('@/store/composer', () => ({ requestVoiceConversationStart: mocks.startVoice }))
vi.mock('@/store/connections', () => ({ $activeConnectionId: { get: () => state.connection } }))
vi.mock('@/store/notifications', () => ({ notifyError: mocks.notify }))
vi.mock('@/store/profile', () => ({
  $activeGatewayProfile: { get: () => state.profile },
  normalizeProfileKey: (p: string) => p,
  ensureGatewayProfile: mocks.ensure,
  newSessionInProfile: mocks.profileSession
}))
vi.mock('@/store/wake-word', () => ({ stopClientCapture: mocks.stop, armWakeWord: mocks.arm }))

import { handleWakeDetected } from './wake-detected'

const payload = { phrase: 'Ei, Nara', request_id: 'wake-event', start_new_session: true }

beforeEach(() => {
  vi.resetAllMocks()
  Object.assign(state, { profile: 'default', connection: 'local', sid: 'current-session' })
})

describe('wake conversation continuity', () => {
  it('uses the foreground session and awaits the host before starting voice', async () => {
    const request = vi.fn().mockResolvedValue({ reuse_session: true, start_new_session: false })
    const newSession = vi.fn()
    await handleWakeDetected(payload, { currentSession: () => state.sid, request, newSession })
    expect(request).toHaveBeenCalledWith('wake.resolve', { ...payload, session_id: 'current-session', surface: 'gui' })
    expect(newSession).not.toHaveBeenCalled()
    expect(mocks.startVoice).toHaveBeenCalledOnce()
  })

  it('preserves new-session decisions and older backend events', async () => {
    const request = vi.fn().mockResolvedValue({ reuse_session: false, start_new_session: true })
    const newSession = vi.fn()
    const actions = { currentSession: () => state.sid, request, newSession }
    await handleWakeDetected(payload, actions)
    expect(newSession).toHaveBeenCalledOnce()
    request.mockClear()
    await handleWakeDetected({ phrase: 'wake', start_new_session: false }, actions)
    expect(request).not.toHaveBeenCalled()
    expect(newSession).toHaveBeenCalledOnce()
  })

  it('does not consult the old profile mission on an explicit profile route', async () => {
    const request = vi.fn()
    await handleWakeDetected(
      { ...payload, profile: 'work' },
      {
        currentSession: () => state.sid,
        request,
        newSession: vi.fn()
      }
    )
    expect(mocks.ensure).toHaveBeenCalledWith('work')
    expect(mocks.profileSession).toHaveBeenCalledWith('work')
    expect(request).not.toHaveBeenCalled()
    expect(mocks.startVoice).toHaveBeenCalledOnce()
  })

  it('keeps the session and rearms the listener when the host fails', async () => {
    const request = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({ resumed: true })
    const newSession = vi.fn()
    await handleWakeDetected(payload, { currentSession: () => state.sid, request, newSession })
    expect(request).toHaveBeenLastCalledWith('wake.resume', {})
    expect(newSession).not.toHaveBeenCalled()
    expect(mocks.startVoice).not.toHaveBeenCalled()
    expect(mocks.notify).toHaveBeenCalledOnce()
    expect(mocks.arm).toHaveBeenCalledOnce()
  })

  it('does not apply a pending decision after the user navigates', async () => {
    const request = vi.fn(async () => {
      state.sid = 'another-session'

      return { start_new_session: true }
    })

    const newSession = vi.fn()
    await handleWakeDetected(payload, { currentSession: () => state.sid, request: request as any, newSession })
    expect(newSession).not.toHaveBeenCalled()
    expect(mocks.startVoice).not.toHaveBeenCalled()
  })
})
