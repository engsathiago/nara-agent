# Nara development handoff

This handoff is for a **development installation**, not a production release or a claim that every
gate in `NARA_DATASHEET.md` has passed. The public source repository is
`https://github.com/engsathiago/nara-agent`; use a clean commit on `main` as the install source.
The phase-by-phase evidence and pending gates are in `docs/NARA_ACCEPTANCE_LEDGER.md`.
The current local Apple Silicon development DMG and ZIP were built from clean code commit
`0bfbfa156f6ad43f18ab37b68c6bd0535bea2965`. Their checksums and integrity checks are in
[`NARA_BUNDLED_MACOS_BUILD_0BFBFA1_2026-12-08.md`](../research/NARA_BUNDLED_MACOS_BUILD_0BFBFA1_2026-12-08.md).
These self-contained files carry the Python runtime. They are ignored by Git and are not public
release assets. They have not been installed or launched and are unsigned and unnotarized.
Check `Contents/Resources/install-stamp.json` against the desired code commit before installation;
rebuild after a code change. Installation and online validation are the next separate step.

## What the code already connects

- `nara` CLI, gateway, Mission Control, Kanban workers, receipts, artifacts, budget admission,
  recovery, independent verification, and the authenticated Nara Office use the same mission store.
- Temporal memory, competence gaps, background study, model registry, Legião specialist resolution,
  voice bridge, Trading Lab, and Reverse Engineering Lab are integrated as documented in the
  datasheet. Their measured scope and limits remain in the phase receipts.
- Office supports versioned mission resume, pause, and cancel; queued task reassignment; and stopping
  a named local run. Pause revokes new work admission. An external effect already in flight may still
  finish and must be reconciled before resuming.
- Desktop and Web Office can record a bounded note for an admitted Kanban run, show the worker's
  reply from the canonical task thread, and reopen newly attributed run history. Recording does
  not prove that the worker read the note; a separate run receipt now shows when the live steer
  channel accepted it. Acceptance does not prove model comprehension or execution. Replies from
  older builds may lack a run link.

## Small validation gate for this handoff

Before merging a change: run the tests for the changed behavior, the relevant lint hook, and CI.
Do not rerun all ZIP studies, desktop installers, platform suites, or live provider benchmarks for
an unrelated change. Record any gate not exercised as pending, never as passed.

When the development installation begins, use one isolated profile and check only the vertical path
that exercises the requested feature: CLI starts, gateway is supervised, Office opens, one mission
creates a Kanban task, a worker produces an artifact, and independent verification settles the
mission. Repeat focused checks after each correction. Full platform, acoustic, learning-transfer,
trading-live, and distribution gates are separate acceptance work.

## Open acceptance work

- Real “Ei, Nara” acoustic model and PT-BR measurements on target hardware.
- General cross-session autonomous learning gain and rollback beyond the specific local exercises.
- Full desktop/app and multi-host reliability under development deployment; local fixtures do not
  replace this test.
- Trading live execution and production policy gates. Research, backtest, and paper evidence do
  not authorize live orders.
- Signed distribution, update/restore on each target OS, and the promised Linux/VPS trial.

The datasheet and `NARA_BUILD_CONTRACT.md` remain the acceptance authority. This shorter document
only reduces repeated testing during development; it does not remove requirements.
