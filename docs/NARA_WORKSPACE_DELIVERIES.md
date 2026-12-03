# Scoped workspace deliveries

`nara-measured` can route a task through the existing isolated scoped executor using
`execution: scoped_workspace`. The core owns the `AIAgent` loop, process, Docker
environment, cancellation, journal and cleanup. Mission Control authorizes input
deliveries, stores output bytes and evaluates the sealed delivery. The synchronous
provider callbacks are `prepare_workspace(request, config)` and
`commit_workspace_delivery(request, config)`; no core module imports Mission Control.

## Configuration and task input

Configure `delegation.backends.nara-measured.scoped_workspace`:

```yaml
terminal:
  image: python@sha256:<actual-local-image-digest>
  docker_host: unix:///path/to/docker.sock
budgets:
  max_output_tokens: 2048
  run_seconds: 90
output_contracts:
  csv_import:
    version: 1
    required_paths: [importer.py]
    allow_extra_files: false
    max_files: 5
    max_total_bytes: 65536
    max_file_bytes: 65536
```

Model routes still come from the configured route pool/inventory. Supported worker
profiles contain `file`, `terminal`, or both. The workspace surface consists of the
native `read_file`, `search_files`, `write_file`, `patch` and/or `terminal` tools;
`process_manage`, delegation and arbitrary MCP tools are not included. Tools must
also be available on the parent. The output contract belongs to the operator's
category configuration; a task cannot replace it.

The first worker can have no input files. A later task selects existing outputs:

Keep conventional and scoped workers in separate `delegate_task` calls. The
preparation hook rejects a mixed batch before it creates bindings or starts a
worker, including when specialist selection is disabled.

```json
{
  "goal": "Run independent tests against the delivered importer",
  "execution": "scoped_workspace",
  "task_category": "csv_import",
  "required_tools": ["terminal"],
  "input_artifacts": [{
    "delivery_id": "<delivery id from the previous result>",
    "source_path": "importer.py",
    "path": "subject.py"
  }]
}
```

Inputs appear under `/opt/nara-worker/inbox`; required output files must be written
under `/opt/nara-worker/outbox`. Paths in metadata are relative. An input selector
does not grant access: its delivery must be committed, complete, unrevoked and in
the same canonical mission. Its bytes and manifest are verified before transfer.
No host file path is accepted as an input or an evaluator output reference.

## Identity, persistence and evaluation

`Mission.worker_deliveries` is projected from the mission event log. Each receipt
is bound to parent session, tool call, task index and observed worker. The delivery
ID hashes that identity; its manifest additionally binds the plan, inputs, output
contract and output files. Individual blobs use content hashes and can be shared
by different producers. Blob metadata is **not** proof of authorship.

The core seals a bounded bundle before requesting the synchronous commit. The
plugin writes blobs and a unique manifest to the existing `ArtifactStore`, then
records `mission.worker_delivery_committed`. Identical retries reuse that receipt;
changed plans/content for the same execution are rejected. An interruption after
artifact writes and before the event can leave uncommitted audit data, but those
blobs cannot be consumed as a delivery. Retrying the sealed commit needs no model
or tool execution. A revoked receipt cannot be restored by retrying its commit.

The stop observation carries `workspace_delivery`. Only a complete, verified
receipt for that execution supplies `case.artifacts` to `ProcessEvaluator`:
`path`, `artifact_id`, `sha256`, `size_bytes`, `media_type`, and `content_base64`.
The evaluator receives the exact bytes and creates its own files. It does not
scan mission artifacts by producer name or read a worker's mutable host path.
Partial delivery is preserved for diagnosis and cannot receive a success grade
or be used as another worker's input. Outcome replay remains idempotent; it does
not rerun an admitted evaluator. Revocation or corruption excludes the delivery
from subsequent verification and routing evidence.

The workspace stop observer returns a digest acknowledgement only after the Office
lease is terminal and, when evaluation is configured, its matching result artifact
and ledger event are durable. A swallowed exception is not an acknowledgement.
Replay can finish interrupted feedback writes using the original stop payload;
it cannot rerun an evaluator whose admission already lacks a completion receipt.
Recovered elapsed time remains unknown when the original stop time was not
observed. Summaries report timed/unknown sample counts, and incomplete timing does
not win a routing latency tie.

`revoke_delivery(store, mission_id, delivery_id)` in `store_deliveries.py` appends
a durable revocation event without deleting evidence. The commit reducer checks
input revocations again under the mission transaction, covering a revocation
between export and commit. Input bytes and selectors vary by task; the routing
cohort retains the tool profile, output contract, image and execution budgets.

## Explicit transfer to another mission

An operator can grant a completed delivery to a different mission with:

```sh
nara mission delivery-import SOURCE_MISSION DELIVERY_ID TARGET_MISSION --actor operator
```

The command returns a new delivery receipt. Use its `delivery_id` in the target
mission's ordinary `input_artifacts` selector. The importer verifies the source
manifest and bounded file bytes, registers the same content-addressed bytes in
the target, and records `mission.worker_delivery_imported` there. Under one
SQLite write transaction it checks that the source receipt is still complete
and unrevoked. A revocation before that commit denies the import; an interrupted
copy without the import event grants no input access. Repeating the command
returns the original receipt.

The grant is a snapshot. Revoking the source *after* import does not revoke the
target's copy; revoke the new target delivery separately to stop future target
consumption. The target event records the source mission, delivery and sealed
manifest hashes for audit. This command does not reassign a mission or its
session owner, and does not grant other source artifacts or memory.

## Boundaries of this increment

The transfer limit is 20 files and 1 MiB total, with per-contract lower limits.
Workspace runs retain the current local scoped adapter and bounded budgets
(128–8192 output tokens, 5–100 seconds). An iteration budget includes the native
finalization behavior; it is not an HTTP request quota.

Automatic handoff/replay uses the same mission and session identity. Cross-mission
file sharing requires the explicit operator command above. The mission API still
does not transfer ownership to a new session. Independently evaluated routing
history remains available between sessions.

This increment does not establish real-model task quality, autonomous online
research, cloud/MCP workspace execution, a full Agent Profile, or the complete
three-real-specialist acceptance gate. Controlled HTTP can verify infrastructure
and file provenance; it cannot demonstrate general model competence.
