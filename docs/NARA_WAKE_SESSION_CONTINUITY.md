# Wake and conversation continuity

The CLI already asks the generic `voice_wake_detected` lifecycle hook whether a
wake should keep its conversation. Desktop and TUI now ask the same hook through
`wake.resolve`, using the foreground session **when the event arrives**, rather
than the session that originally armed the listener.

Mission Control returns `reuse_session=true` while the current conversation has
an active mission. Its terminal states do not reopen a mission. With no active
mission, the event's `start_new_session` setting is preserved; `false` never forces
a new chat. Explicit New chat actions and profile selection remain separate.

## Wire and identity

- `wake.detected.request_id` is created once for each emitted detection. The client
  forwards it, the phrase, surface, current session, and session-creation preference
  to `wake.resolve`. The RPC does not create a session or invoke a model.
- The gateway binds the request's owning profile using the existing profile scope.
  A legacy sidecar session translates its live agent's conversation identity; the
  canonical session identity passes through unchanged. No cross-profile mission
  search or new session ownership registry is introduced.
- The plugin stores the first wake timestamp. Repeated deliveries and competing
  writes accept only the same event payload, and read the current mission status
  before returning the reuse decision.
- Desktop/TUI await the decision before voice capture. A pending decision cannot
  replace a conversation selected meanwhile. Failure or stale navigation resumes
  the listener. Desktop reattaches its existing client PCM feed after a confirmed
  resume, only while the original profile/connection is still current.
- A wake routed to another profile does not query the old profile's mission. TUI
  retains its profile-switch hint; Desktop uses its existing explicit profile
  switch path. Events without `request_id` retain older-backend compatibility.

## Validation and limits

Native Python tests drive the detection callback, typed gateway handler, lifecycle
hook and real MissionStore. They cover a different arming/current session, replay,
legacy identity, two isolated profile stores, cancellation and competing receipt
writes. The hook delivery test supplies the existing plugin callback at the
lifecycle seam. A separate vertical test in
`tests/plugins/mission_control/test_voice_wake_discovery.py` discovers the bundled
Mission Control plugin in a temporary profile, calls the real gateway method and
confirms that the persisted wake event is idempotent. Desktop/TUI tests
exercise their actual event actions, including failure, new-session decisions,
stale navigation and profile routing. No audio recording, inference or detector
training is performed by these tests.

This closes a conversation-routing defect, **not Gate 6**. Real PT-BR recognition,
false-wake rates, acoustic barge-in, latency and the full voice→mission→spoken
progress/reconnect journey remain separate acceptance work. The repository ships
only `tools/wakewords/README.md`, not promoted “Ei, Nara” model weights. The local
synthetic experiment referenced by
`research/NARA_SYNTHETIC_WAKE_TRAINING_GATE_2026-11-29.md` still has SHA-256
`e867d736f4363c59c28f25a7cba60fbe4420667329fc07cf16ce8f18b6580d01`; its reported
2/4 positive detections and 1/8 false wakes are insufficient. A human PT-BR corpus,
reserved holdout and hardware evaluation are required by
`evals/voice_presence/DATASET.md`. No personal microphone capture was added.
