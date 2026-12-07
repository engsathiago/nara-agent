# Cross-profile mission worker gate — 2026-12-07

The baseline reproduced `mission_admission`: a mission created in the default
profile linked a Kanban card assigned to `report-writer`; the default profile
admitted dispatch, but the assigned profile saw no local mission binding.

This change freezes the origin profile in new cross-profile creation keys and
resolves the owning Mission Store only after the shared board and the stored
mission request agree on board, key, task ID and assignee. The trusted Mission
Control hooks use that store for run admission, receipts, result artifacts,
ledger events and completion. The worker's model, config and secrets remain
those of its assigned profile. A missing or mismatched origin binding denies
admission; capped missions still require an enforceable cost contract.
The owner freezes a mission-task flag in the worker policy. If board
provenance later becomes unavailable, `pre_tool_call` blocks the effect instead
of allowing an unreceipted tool call; delegated children do not inherit the
flag.

The real-process fixture in
`tests/plugins/mission_control/test_chat_kanban_worker_receipt.py` ran one
controlled-model cross-profile case. Chat started the mission and linked a
task, Kanban spawned a worker in the named profile, `write_file` and
`kanban_complete` settled receipts in the origin, and independent SHA-256
observation completed the mission. Same-profile verified-file and focused
admission, effect, budget, bridge, task-surface and gateway tests passed.

Limits: one controlled model, one file task, one host. No claim of longitudinal
reliability, multi-host delivery, autonomous free-form synthesis, or improved
team quality follows from this gate.
