# Nara local mission worker pilot — 2026-12-06

The installed `nara` command ran a real Mission Control to Kanban worker path
with local `qwen3.5:4b` in the separate `homologacao` profile. The durable
mission `homolog-worker-20261206` had one exact file criterion and was bound to
the chat session exercised in the preceding local pilot.

1. A task assigned to the named profile was refused by dispatch from the
   default profile (`respawn_guarded: mission_admission`). Dispatch with
   `nara -p homologacao kanban dispatch --max 1` started a worker.
2. The first worker marked its task done but wrote extra text. The mission
   remained `running`; no artifact or passing verification had been added.
3. The operator added a correction task with an exact `printf` command. The
   second local worker wrote `b'Worker Nara operacional'` (23 bytes). A Python
   read outside the agent confirmed the bytes.
4. The operator attached the file as a content-addressed artifact, independently
   compared the snapshot with the predefined text and SHA-256, then recorded
   verification and completed the mission. The final mission has two done
   Kanban tasks, one artifact and one passing verification.
5. The separate temporal memory plugin consolidated the completed mission into
   one inactive candidate. Its steps were generic tool calls, not a measured
   improvement; it was not promoted.

This demonstrates the installed local worker, persistent task and mission
states, profile admission, artifact storage and completion gate. Correction,
artifact attachment and criterion checking were operator directed. It does
not demonstrate autonomous replanning or held-out learning gain.

The pilot also revealed that the original `verify-artifact` command checked
stored artifact integrity but did not compare the file with the criterion.
This change adds `--expected-sha256` for deterministic file criteria. The
expected digest must be derived from the declared output before execution;
the option does not evaluate arbitrary natural-language criteria.

The mission projection still showed both worker leases as active after the
cards reached `done`. The terminal Kanban callback did not release them.
Mission Control now releases the matching lease on `done` or `blocked`, and
gateway housekeeping repairs leases left active by earlier missed callbacks.

The earlier memory candidate was created from generic runtime intentions such
as `execute tool terminal`. It remains inactive. Subsequent consolidation now
skips missions with no specific confirmed action, even when a verification was
recorded; a verified outcome alone is not a reusable procedure.
