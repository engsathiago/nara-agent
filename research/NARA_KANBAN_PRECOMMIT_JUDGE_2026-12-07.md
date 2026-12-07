# Kanban pre-commit judge and cross-profile cloud pilot — 2026-12-07

## Reproduction on main

In an isolated default-profile mission, a real Kanban worker assigned to a
named profile used `gpt-oss:120b-cloud` to write a local file. Its bytes matched
the requested SHA-256. The task text also said to call `kanban_complete`.
The goal-mode judge ran *inside* that call, before the board could commit it,
and rejected eight attempts because `kanban_complete` had not already run.
The worker blocked the task even though the file existed. The originating
mission recorded 23 settled tool receipts but no verification. This is a
pre-commit circular condition, not evidence that the file was absent.

## Change

Both the worker tool and CLI handoff gates now send trusted runtime context
to the judge: the exact Kanban handoff is in progress and will commit only if
accepted. The judge must still evaluate the substantive deliverable from the
worker's summary. The normal goal loop, board mutation and Mission Control's
independent file verifier are unchanged.

## Validation

Focused Kanban goal-gate tests passed (17), including both tool and CLI
handoff context. `scripts/check --staged` passed all 16 checks. In a fresh
profile pair under `/private/tmp`, the same cloud model completed one file
task in a real dispatcher run. The origin mission finished `completed`, with
the card `done`, three confirmed tool receipts (`execute_code`, `write_file`,
`kanban_complete`), and one independent `chat-file-verifier` result `pass`.
The 30-byte file had SHA-256
`fd8de135488996393b4c468dd33f09bf268ba91492be7faa6b033df0ecf68c7c`.
The `kanban_complete` receipt settled at event 15, verification was recorded
at 17, and the terminal mission transition occurred at 19.
The compact [receipt](evidence/nara_kanban_precommit_cloud_2026-12-07.json)
has SHA-256 `5c2734bdb47427011728865b8143dec0b9062731c144a9050d16cc0af79d5d5f`.

The result is one controlled task with a real cloud model, not a reliability
rate. An earlier Qwen 4B local run timed out with the wrong bytes. A cloud
retry with a long macOS temporary path hallucinated path segments and blocked;
the passing run used a short path and explicit file-tool instruction. Long
paths, other task types, model selection, multi-host execution and repeated
success remain open.
