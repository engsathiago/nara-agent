# Scoped terminal execution through delegation routes

A delegation provider can opt a task into the existing isolated terminal executor
without constructing a conventional in-process child or writing an exact-goal worker configuration.
The provider returns ordinary model route fields plus this trusted output:

```json
{
  "provider": "custom",
  "model": "installed-model:tag",
  "base_url": "http://127.0.0.1:11434/v1",
  "worker_profile": {"version": 1, "toolsets": ["terminal"], "max_iterations": 4},
  "scoped_execution": {
    "version": 1,
    "backend": "ollama-local-terminal",
    "memory_ids": ["record-id"],
    "terminal": {
      "image": "python@sha256:<64 lowercase hex characters>",
      "docker_host": "unix:///absolute/local/docker.sock"
    }
  }
}
```

`scoped_execution` cannot be a model-facing task parameter. Providers declare
their own selection parameters; the core consumes only the resulting contract.
No core import of a specific planner or plugin is needed. The existing static
`scoped_memory_workers` configuration and conventional routes remain supported.

The selected provider must be `custom` or `ollama`, with an explicit IPv4 loopback
HTTP port and exact `/v1` path. Credentials must be absent or `no-key-required`.
The route cannot include profile, fallback, request, service-tier or reasoning
overrides. Global delegation fallbacks and request overrides also refuse scoped
dispatch. The parent model and credentials are never inherited. Before admission,
core queries `/api/show` at each selected local endpoint and rejects remote-model
metadata. This checks endpoint metadata, not the honesty of a compromised daemon.

The parent must have terminal capability; the worker profile must contain only
`terminal`. Each worker gets the lesser of its profile iteration limit, the global
limit, and eight iterations. An explicit `max_worker_cost_usd` still refuses this
executor because it has no verified request-cost ceiling. One-shot child-count
limits remain active and replay does not consume another child.

Task `context` is explicit instruction text, limited to 32,000 characters, and
`goal` is limited to 16,000 characters. They are distinct from the memory snapshot
and do not import the parent's conversation, SOUL, skills or prefill. Each task
selects 1–32 distinct memory IDs. Only the MemoryBroker creates the worker ID and
the transient grant; records are revalidated on reading and summary redelivery.
The terminal worker still has no host bind mount or network access.
The isolated terminal commands run inside Docker. The supervisor and fresh-profile
AIAgent inference client run in host processes; this is not whole-agent virtualization.

The model, endpoint port, instructions, goals, memory IDs, terminal settings and
effective limits are frozen into the existing envelope journal before admission.
Changing any of them under the same session/tool-call identity refuses execution.
Recorded receipts replay without another model probe or inference. An admission
without a receipt remains indeterminate and is never automatically retried.
Planner bindings should likewise freeze model selection so changing a ranking
does not reinterpret a previously issued envelope.

All-scoped batches run concurrently up to `delegation.max_concurrent_children`.
Each worker uses the existing supervisor, cancellation polling, owner pipe and
owned-container cleanup. Office observations still originate from the runtime
worker ID, and do not constitute independent answer verification. Failed receipt
collection carries unknown inference usage, never an invented zero cost.

This executor currently requires joined delivery: a one-shot session, an inline
gateway session, or a runtime that already requires synchronous delivery. A
normal interactive background session is refused with guidance. Mixed scoped and
conventional batches, output schemas, images, groups, command overrides and
orchestrator roles are refused before worker admission. Split such work into
separate calls. This contract does not promote scoped execution to the default
or claim isolation for other toolsets.

## Execution observations

Conventional and routed scoped children emit `subagent_execution` with an additive
`execution` version-1 payload. Existing hooks with narrow signatures continue to
receive only their declared arguments. A trusted delegation backend may return
`observation_context`, an opaque JSON object of at most 16 KiB, to connect a frozen
external evaluation protocol to its execution. This field is not model-facing and
is not executable instructions. Scoped journals include it in the envelope hash;
replayed receipts do not emit a second execution or trigger a second evaluation.

The payload carries tool-call ID, zero-based task index, runtime worker/session
IDs, exact goal and task-context SHA-256 values, effective instruction-context
hash, iteration/profile limits, and the actual requested tool names/schema hash.
Start has no outcome. Stop includes duration, usage when observed, explicitly
unknown cost when unpriced, and up to 16,000 characters (at most 64 KiB) of the
forced-redacted output. The output hash/byte count describe precisely that
published summary. `summary_redacted` and `summary_truncated` disclose transformations;
evaluators must not grade transformed or incomplete text as the original answer.
Completion always carries `answer_verified: false`: it is not a correctness grade
or evidence that arbitrary filesystem artifacts were validated.

Route attempts come from the child agent's actual request/response/error seams,
including fallback changes. They report model, provider, sanitized endpoint hash,
SDK response model, proxy-reported served model, usage, prompt hash and tool schema.
Endpoint hashes preserve the actual URL path (including a trailing slash), while
excluding credentials, query and fragment. These observations cover Nara main-turn
requests, not invisible SDK HTTP retries, auxiliary calls or independent attestation
of the model server. MoA routes are explicitly unknown because reference calls are
outside this seam. `pending`, missing response identity or a bounded/truncated
collector is likewise unknown. API-call totals do not claim a total HTTP count.
No messages, raw prompts or credentials are retained in the attempt evidence.

Before delegation hooks select a route, the host supplies `execution_environment`
as hook metadata, never a model-facing argument. Its version-1 envelope has
`status`, `sha256`, and five hash-only `components`: `toolsets_sha256`,
`tools_sha256`, `prefill_sha256`, `instruction_prefix_sha256`, and
`delegation_context_sha256`. The combined SHA-256 hashes canonical JSON of the
components (sorted keys, compact separators, UTF-8 without ASCII escaping).
The snapshot covers parent enabled/disabled toolsets and valid names, actual tool
schemas, inherited prefill, the already-rendered stable instruction prefix plus
ephemeral instructions, and the child's task-free workspace/role/depth scaffold.
It excludes the current task input and the volatile timestamp-bearing prompt.
Missing or unrendered state produces `status: unknown`, `sha256: null`, and empty
components. Execution start/stop carry the host snapshot from child construction
or scoped admission; consumers
must match it to the frozen preselection envelope and exclude unknown environments
from comparative routing. No raw instructions or prefill are published.

## Host capabilities before route selection

New executions use `execution_environment.version: 2`. Its sixth component,
`capabilities_sha256`, binds a names-only `execution_capabilities` envelope supplied
to `pre_tool_call` and carried into execution observations. Version 1 remains an
older observation format; it does not supply capability evidence for joint selection.
The version-1 capabilities envelope has exactly `version`, `status`, `role`,
`tools`, `toolsets`, `default_tools`, `sha256`, and `environment_sha256`.

A known snapshot contains the current depth-derived child role, a sorted union of
allowed tool names, a mapping from each admitted strict-profile toolset to its
available tool names, and the default child surface when no profile narrows it.
A present toolset with an empty list has no available operation; an absent toolset
is not admitted by the strict-profile resolver. Neither grants a missing capability.
Aliases, composites, inherited disabled toolsets and role-specific exclusions use
the same resolver as child construction. Orchestrator delegation is an explicit
role grant only in the default child surface, matching the existing runtime.

The inventory checks the live session-scoped registry catalog and the parent's
actual tool names and schemas. Installed tools hidden from that session do not
count. When an admitted `tool_call` bridge exists, its canonical uncollapsed
catalog supplies deferred operations; otherwise only directly admitted schemas
count. Environment v2 hashes both visible and callable schemas without exposing
those schemas, prompts, paths or credentials in the capability envelope.

The capability digest hashes canonical JSON of `version`, `status`, `role`,
`tools`, `toolsets`, and `default_tools`. The environment then includes that digest;
`environment_sha256` points back to the resulting environment hash, without a
circular digest. Snapshots permit at most 128 toolsets, 512 distinct tools, names of
at most 128 characters and 64 KiB of serialized capability metadata. Missing or
inconsistent state produces unknown status, null role/hashes, empty lists and an
empty mapping. A known empty surface stays distinct from unknown.

The host revalidates after preparation and before constructing or admitting any
child. A changed snapshot refuses that call. A parent-and-call-scoped ContextVar
carries the admitted snapshot into ordinary and parallel scoped observations;
its token resets on every exit, including exceptions and cancellation. This does
not mutate model-facing arguments, the parent's schemas or its cached prompt.

`runtime.callable_surface` separately records the actual constructed child's
available names and canonical schema hash, with `status: known|unknown`.
Conventional children supply it after construction; scoped children supply it
from the fresh process after the terminal-only restriction. Unknown has an empty
list and null hash. It uses the same 512-name, 128-character and 64-KiB bounds.
Consumers checking required operations must combine this surface with observed
request tools (a direct name or the admitted bridge for a deferred operation).
This is availability evidence, not proof that a tool was used or that an external
service will remain reachable later; the existing actual request evidence remains
separate from both parent and child snapshots.

## Paired scoped execution

A backend may expand a request into original tasks followed by extra challengers.
Only scoped terminal routes support the optional trusted `execution_pair` route
field: `{version: 1, id, role: "control" | "challenger", source_task_index,
original_context_sha256}`. The ID is a bounded opaque string (1–128 characters);
the source is the original control's zero-based index. The hash describes the
original context before specialist instructions. This field is never a model
argument. The backend freezes original context; core compares the supplied hash,
exact goal, memory IDs, terminal settings, worker profile and effective iteration
budget across exactly two members. Final specialist instructions and selected
local models may differ. Conventional tasks cannot participate in a pair.

The existing WorkerJournal stores one private, immutable snapshot per pair and
call envelope. The initial read observes all assigned active records within one
SQLite read transaction (up to 32 records, 16,000 characters each; serialized
snapshot capped at 2 MiB). Both ordinary scoped supervisors receive independent
grants over that same snapshot. Every broker read still checks the current active
record and its content; revocation or alteration denies the read without replacing
the frozen content. Data already delivered to a running subprocess cannot be
retracted by this check. Replay loads the stored snapshot and rechecks
current memory authorization/content without replacing the frozen data. A changed
or unavailable record refuses replay. Admission without a completion receipt
remains indeterminate and never starts another inference. The snapshot follows
the journal's profile-local permissions and retention.

Original result indices remain unchanged; appended challenger results explicitly
carry `execution_pair.role` and `source_task_index`. Paired lifecycle observations
and results add `snapshot_sha256` and `execution_budget_sha256` to the pair metadata.
The latter hashes `{worker_profile, max_iterations, terminal}` using canonical JSON
(sorted keys, compact separators, UTF-8). The terminal contains its pinned image
digest and Docker endpoint. It does not hash runtime constants such as the
1,024-token response cap or 100-second agent budget; the consuming verifier must
bind the runtime fingerprint for those comparisons. This is a frozen execution
contract, not evidence that
a container started or a worker succeeded: actual container inspection, cleanup
and independent evaluation retain their existing evidence. Nonpaired envelopes
and results remain unchanged. Task-specific specialist text is not required to be
identical, and no cached parent prompt is mutated.

Extra workers never displace originals at session admission. Original tasks must
fit the existing batch limit; backend-validated paired challengers may follow them
(up to one per original), while the same `max_concurrent_children` executor limit
still applies. Fan-out goal-length validation counts originals only, preserving a
valid short single-task goal when a challenger is added; placeholder and template
validation still checks every task. A limit of one executes a pair sequentially. Unpaired or
conventional batches retain their original task-count limit, and model-supplied
pair metadata cannot authorize expansion.

Pending originals are preflighted and charged against the one-shot session budget
first. If an extra challenger's model is unavailable or no session slot remains,
the journal durably records `status: skipped`, `api_calls: 0` with its explicit pair
role and reason. The original proceeds; replay returns the same skip without a
new probe or inference. Failure of an original still follows ordinary refusal
semantics. An incomplete pair is not evidence of a successful comparison; its
consumer must exclude it from paired quality credit. Session charging uses the
existing counter under a short shared lock; it is separate from plugin exploration
quota reservations and never refunds an uncertain admission.

## Guidance for narrowed tool surfaces

Before the first request, terminal descriptions (including the PTY property)
and remote-backend environment hints are rendered from the tools actually exposed
on that session. The normal full surface retains its existing terminal guidance.
The scoped subprocess reapplies the same renderer after narrowing its schema to
`terminal`. Rendering copies schema dictionaries; it does not modify the registry,
other sessions, or previously sent prompt prefixes. Deferred Tool Search catalogs
and bridges remain available, but the terminal description does not recommend
calling an absent direct tool name.

This corrects a demonstrated mismatch between advertised tools and scoped prompts;
it does not establish better model accuracy or attribute every pilot failure to
that mismatch.

Terminal result guidance also receives the existing host-owned `enabled_tools`
argument through registry dispatch. Foreground truncation, background launch,
timeout promotion, yield, subagent handoff, and argument/PTY guidance name other
tools only when supplied by that call. Model arguments cannot set this surface;
unknown/empty surfaces never borrow the last process-global catalog. A deferred
`tool_call` bridge alone does not establish any particular direct tool name.
Execution, process ownership, notification delivery, and cleanup are unchanged.

The stdout collector saves overflow on the Nara host. Local results can recommend
the supplied file readers; remote-backend results identify the host reference
without promising that its path exists inside Docker/SSH or a plugin backend.
Internal `_host_local` execution also does not establish that subsequent tools use
the host filesystem: those tools still follow their configured backend.
This does not mount, copy, or grant access to spill files. General command-specific
diagnostics outside these terminal result renderers have not been exhaustively
audited, and no improvement in model accuracy is claimed.
