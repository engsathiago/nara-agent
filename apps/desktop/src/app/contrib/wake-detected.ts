import type { WakeDetectedPayload, WakeResolveResult } from '@nara/shared/gateway-events'

import { translateNow } from '@/i18n'
import { activateWakeIndicator } from '@/lib/wake-indicator'
import { playWakeSound } from '@/lib/wake-sound'
import { requestVoiceConversationStart } from '@/store/composer'
import { $activeConnectionId } from '@/store/connections'
import { notifyError } from '@/store/notifications'
import { $activeGatewayProfile, ensureGatewayProfile, newSessionInProfile, normalizeProfileKey } from '@/store/profile'
import { armWakeWord, stopClientCapture } from '@/store/wake-word'

import type { AmbientGatewayRequest } from './session-rpc-dispatcher'

interface WakeActions {
  currentSession: () => null | string
  newSession: () => void
  request: AmbientGatewayRequest
}

/** The foreground session can change after arming; resolve it only when the wake arrives. */
export async function handleWakeDetected(payload: WakeDetectedPayload | undefined, actions: WakeActions) {
  stopClientCapture()
  playWakeSound()
  activateWakeIndicator()
  const profile = normalizeProfileKey($activeGatewayProfile.get())
  const connection = $activeConnectionId.get()
  const sid = actions.currentSession()
  const target = payload?.profile?.trim()

  const resume = async () => {
    const result = await actions.request<{ resumed?: boolean }>('wake.resume', {}).catch(() => null)

    if (
      result?.resumed &&
      normalizeProfileKey($activeGatewayProfile.get()) === profile &&
      $activeConnectionId.get() === connection
    ) {
      await armWakeWord(actions.request)
    }
  }

  try {
    if (target && normalizeProfileKey(target) !== profile) {
      // This is an explicit profile route, never a lookup in the old profile's mission.
      await ensureGatewayProfile(normalizeProfileKey(target))

      if (payload?.start_new_session !== false) {
        newSessionInProfile(target)
      }
    } else {
      // Absence of request_id identifies a backend predating wake.resolve.
      const decision = payload?.request_id
        ? await actions.request<WakeResolveResult>('wake.resolve', {
            session_id: sid || '',
            request_id: payload.request_id,
            phrase: payload.phrase,
            surface: 'gui',
            start_new_session: payload.start_new_session
          })
        : { start_new_session: payload?.start_new_session !== false }

      if (!decision) {
        throw new Error('Wake session resolution returned no decision')
      }

      if (
        actions.currentSession() !== sid ||
        normalizeProfileKey($activeGatewayProfile.get()) !== profile ||
        $activeConnectionId.get() !== connection
      ) {
        await resume()

        return
      }

      if (decision.start_new_session) {
        actions.newSession()
      }
    }

    requestVoiceConversationStart()
  } catch (error) {
    notifyError(error, translateNow('notifications.voice.couldNotStartSession'))
    await resume()
  }
}
