# Nara development handoff

This handoff is for a **development installation**, not a production release or a claim that every
gate in `NARA_DATASHEET.md` has passed. The public source repository is
`https://github.com/engsathiago/nara-agent`; use a clean commit on `main` as the install source.
The phase-by-phase evidence and pending gates are in `docs/NARA_ACCEPTANCE_LEDGER.md`.
The local Apple Silicon package `apps/desktop/release/Nara-dev-b7957bc-mac-arm64.zip` was built
from clean source commit `b7957bcd0353332e4be384720ca2759d06f8364b` with `pnpm run pack`.
Its SHA-256 is `4c1c23beb39e1565806520d31dec8dabfe2fae42aa2985fd10976a9c0c52512a`.
The package is an unsigned, unnotarized **bootstrap** desktop app, not a bundled runtime or
cross-platform installer. This local archive is ignored by Git and is not a public release asset.
The app's `Contents/Resources/install-stamp.json` identifies its source
commit; compare it with the desired commit before installation. Rebuild after code changes.
Installation and online validation remain the next step after this handoff.
An additional self-contained Apple Silicon DMG and ZIP were built from clean commit
`87afa09ce77ca7d7dae332de519e025f5f51a131`. Their local checksums, build
conditions and limits are in
[`NARA_BUNDLED_MACOS_BUILD_87AFA09_2026-12-08.md`](../research/NARA_BUNDLED_MACOS_BUILD_87AFA09_2026-12-08.md).
They carry the Python runtime but are unsigned, unnotarized development artifacts;
neither has been installed or launched for this handoff.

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
