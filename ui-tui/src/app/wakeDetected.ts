import type { WakeDetectedPayload } from '@nara/shared/gateway-events'

import { t } from '../i18n/runtime.js'
import { rpcErrorMessage } from '../lib/rpc.js'

import type { GatewayEventHandlerContext } from './interfaces.js'
import { getUiState } from './uiStore.js'

/** Resolve continuity against the foreground session, not the session that armed the mic. */
export async function handleWakeDetected(ctx: GatewayEventHandlerContext, payload?: WakeDetectedPayload) {
  const { gw, rpc } = ctx.gateway
  const resume = () => rpc('wake.resume', {}).catch(() => undefined)

  try {
    const wakeProfile = payload?.profile?.trim()
    const ownProfile = getUiState().info?.profile_name || 'default'

    if (wakeProfile && wakeProfile !== ownProfile) {
      ctx.system.sys(t('gatewayMsg.wake.otherProfile', wakeProfile))
      await resume()

      return
    }

    const currentSid = getUiState().sid

    // Older backends do not announce request_id or implement wake.resolve.
    const decision = payload?.request_id
      ? await rpc<{ start_new_session: boolean }>('wake.resolve', {
          session_id: currentSid || '',
          request_id: payload.request_id,
          phrase: payload.phrase,
          surface: 'tui',
          start_new_session: payload.start_new_session
        })
      : { start_new_session: payload?.start_new_session !== false }

    if (!decision) {
      throw new Error('Wake session resolution returned no decision')
    }

    if (getUiState().sid !== currentSid || (getUiState().info?.profile_name || 'default') !== ownProfile) {
      await resume()

      return
    }

    if (decision.start_new_session) {
      await ctx.session.newSession()
    }

    const sid = getUiState().sid

    if (!sid) {
      await resume()

      return
    }

    ctx.voice.setVoiceEnabled(true)
    await (gw.isCanonical
      ? gw.request('slash.exec', { command: 'voice on', session_id: sid })
      : rpc('voice.toggle', { action: 'on' }))
    await rpc('voice.record', { action: 'start', session_id: sid })
  } catch (error) {
    ctx.system.sys(t('gatewayMsg.wake.failed', rpcErrorMessage(error)))
    await resume()
  }
}
