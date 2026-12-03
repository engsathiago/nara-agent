# Scoped workspace deliveries

Version 2 extends the existing scoped worker supervisor, Docker backend, owner
pipe and WorkerJournal. Version 1 remains the terminal/text-result contract.
There is no second worker executor and no model-executed code on the host.

The trusted delegation route contains `scoped_execution` with these fields:

```json
{
  "version": 2,
  "backend": "ollama-local-workspace",
  "memory_ids": [],
  "terminal": {"image": "<digest-pinned image>", "docker_host": "<local Unix socket>"},
  "workspace": {
    "version": 1,
    "inputs": [{"delivery_id": "<authorized delivery>", "source_path": "<relative source>", "path": "<relative input>"}],
    "input_manifest_sha256": "<canonical metadata digest>",
    "output_contract": {
      "version": 1,
      "required_paths": ["<relative deliverable>"],
      "allow_extra_files": false,
      "max_files": 20,
      "max_total_bytes": 1048576,
      "max_file_bytes": 1048576
    }
  },
  "budgets": {"max_output_tokens": 1024, "run_seconds": 100}
}
```

Bounds are explicit: 0–32 memory IDs, at most 20 input/output files and 1 MiB
aggregate input/output bytes, 128–8192 requested output tokens, and 5–100 run
seconds. The profile/global iteration intersection still applies, capped at eight.
Profiles are exactly `file`, `terminal`, or `file` plus `terminal`. File tools are
the native `read_file`, `search_files`, `write_file`, and `patch`; every required
tool must be available to the parent. The contract does not expose process
management, Tool Search, web, MCP, or arbitrary AgentProfiles.

A cloud model can use the same Docker workspace with backend
`ollama-cloud-workspace`. Its trusted route must set `provider: ollama-cloud`, a
`model` ending in `:cloud`, and `base_url: https://ollama.com/v1`; it must omit
`api_key`. The owning profile supplies `OLLAMA_API_KEY` as a secret. Terminal-only
version 1 remains local. Cloud admission checks the owner key and exact model
name in the provider catalog before a durable worker claim. The key is absent
from the frozen route and journal; it crosses the supervisor's stdin pipe into
a temporary host worker process. That process calls the cloud model while file
and terminal tools stay inside the Docker container without a network or host
directory mount. Task text, granted memory and workspace inputs can reach the
cloud model through its prompt and tool results, so use this backend only when
those data may be sent to Ollama Cloud. Fallback routes are disallowed.

The worker sees authorized files in `/opt/nara-worker/inbox`, scratch space in
`/opt/nara-worker/workspace`, memory records in `/opt/nara-worker/context.json`,
and writes deliverables into `/opt/nara-worker/outbox`. Input metadata and bytes
are frozen in the host journal before inference. The snapshot records delivery,
not proof that the model read each input; the private container's working files
are not an immutable filesystem. No user host directory is mounted.

`DelegationProvider.prepare_workspace(request, config)` and
`commit_workspace_delivery(request, config)` are synchronous JSON methods,
defaulting to refusal. Requests carry host-owned identity (parent session, call
ID, task index and worker ID), opaque observation context, the exact execution
specification without its resolver-only port, and a plan hash. Preparation runs
after the native start observation and returns an authorized input manifest,
matching file bytes as base64 and the frozen output contract. Input selectors
refer to delivery provenance, never arbitrary host paths or bare blob hashes.

The child announces a candidate after its native agent run and waits for the
supervisor. The supervisor confirms the original container ID, task label, image,
network/mount isolation, pauses the container, and exports only its outbox through
the Docker daemon. The bounded tar reader rejects links, special entries, sparse
files, traversal, duplicate/overlapping paths and budget overflow. It never
extracts the archive onto the host filesystem. The journal commits the complete
output bytes, summary, execution metadata and integrity hashes before acknowledging
cleanup. Only confirmed container cleanup permits the provider commit callback.

The callback publishes/revalidates an idempotent delivery manifest and returns
artifact IDs with path, size and content digests. Core checks those against the
sealed bytes and recomputes the manifest digest including identity, plan, inputs
and output contract. The native result and stop observation carry the full
`workspace_delivery` receipt. Runtime evidence includes `workspace_execution`
with the input/output-contract hashes and explicit budgets. A summary does not
substitute for an artifact. Missing required files or an incomplete native run
produces a partial delivery, never completed quality credit.

An admitted worker without a seal remains indeterminate. Once sealed, interruption,
lost callback replies or process restart can only reauthorize inputs, confirm
cleanup and repeat the same idempotent commit; they never run the model again.
Completed receipt replay also revalidates current input/output authority. Replay
does not emit another start or repeat an admitted grade. A kernel-held lock on the
journal's worker identity excludes concurrent execution/recovery; an active retry
cannot charge, probe, clean up or commit the original owner's workspace.

Start/stop observations use a durable outbox in the same journal. A crash between
artifact commit and stop is reconciled with the original identity and execution
evidence. A checkpointed stop is redelivered unchanged if its acknowledgement was
lost; canonical consumers must deduplicate it. If the stop was never observed,
its duration is unknown, not zero or time spent waiting for recovery. Delivery
pending defers stop, so a transient commit failure does not finalize the task before
retry. A previously admitted indeterminate stop is never replaced by another grade.
Delivery pending and unknown cleanup never become completed receipts.

If the child process exits before sealing, it writes only its task ID and a
bounded failure kind (`timeout`, `connection`, `rate_limit`, `authentication`,
`provider_rejected`, `container_command`, or `worker_failed`). The supervisor
validates that marker and returns `failure_kind` with unknown API usage. It
never copies exception text or child stderr into a mission receipt. Missing or
invalid markers become `worker_failed`; uncertain Docker cleanup still takes
priority and remains `indeterminate`. This diagnostic applies to future runs;
it does not classify earlier generic failures retrospectively.

For workspace stop only, a canonical consumer returns
`{"workspace_observation_ack":{"version":1,"execution_sha256":"<digest of execution payload>"}}`
after confirming its durable Office/outcome effects. An absent or mismatched ACK
leaves `pending_observation`: normal hook dispatch swallowing an exception is not
proof of completion. Redelivery uses the exact checkpointed payload and the
consumer's existing idempotent stop/grade identity. Version 1 hooks are unchanged.

Recovery still requires the provider's current canonical mission authorization.
If a lease was already ended or expired, a new delivery remains indeterminate
without a new inference or grade; this is not unrestricted recovery after any delay.

These limits cover bounded file handoffs, not arbitrary projects or representative
model quality. Full AgentProfiles, web/MCP execution, larger workspaces and
broader budgets remain separate requirements. A cloud trial proved the real
worker and Docker boundary; one native Mission Control task then delivered a
real cloud-generated file, received an independent grade and replayed without
another model call. A complete three-specialist cloud handoff, representative
quality and conventional-worker isolation remain open. Tests of controlled HTTP execution
prove orchestration; they do not establish autonomous model reliability.
