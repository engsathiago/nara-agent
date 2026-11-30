# Joint specialist, model and profile selection

This extends the existing native `delegate_task` preparation hook. It does not introduce another
executor, AgentFactory runtime, model-facing evaluator, or mission completion authority.

## Activation and trusted inputs

Joint historical selection requires `delegation.backend: nara-measured`, a configured
`outcome_evaluators.<task_category>` contract bound to a real mission, and known host capabilities.
The host provides `execution_environment` version 2 and `execution_capabilities` version 1 to the
pre-tool hook. Model arguments cannot provide this authority.

Environment version 1 remains readable for older observations. Version 2 adds
`components.capabilities_sha256`. The capabilities envelope contains `version`, `status`, `role`,
`tools`, `toolsets`, `default_tools`, `sha256`, and `environment_sha256`. Its content hash excludes
the final two hash fields, and its environment reference must match the host environment hash.
Only actual host-available tool names are included. A syntactically valid profile unavailable on
the current host is an incompatible candidate, rather than malformed configuration.

The optional task argument `required_tools` is an array of 1–64 unique exact tool names, each at
most 128 characters. Every name must be available to the selected child profile. A toolset name
such as `web` is insufficient to express a requirement for a particular function such as
`web_search`; use the exact function name. Scoped workers also require `terminal` implicitly.
Explicit requirements work without an evaluator, using a frozen constrained route without
creating a grade. Without a known host snapshot, explicit requirements fail clearly. Backend
calls that bypass the preparation hook cannot silently ignore this argument.

## Selection

1. Resolve the ordinary legacy choice, preserving its existing competence bonus, threshold and
   ambiguity margin. This remains the fallback and is not new verified evidence.
2. Obtain up to five relevant candidates from the existing Legião and installed-skill catalogs,
   using raw lexical scores at least 0.4. Include the legacy fallback when needed. Historical
   competition never uses `CompetenceRegistry.best_score` or substring matches as an advantage.
3. Cross these specialists with configured model routes. Validate profile/configuration structure;
   discard combinations that fail the model modality/context requirements, profile intersection,
   host availability, or exact required tool names. Scoped routes retain their local terminal
   restrictions. Only the winning specialist's full instructions are appended to the child context.
4. Consult verified ordinary outcomes once for the task's pool. Match the full existing
   configuration key: rubric, specialist prompt, route/profile, runtime/configuration, dispatch
   settings and host environment. Do not mix these outcomes into benchmark cohorts.
5. Rank matching observations by success rate among independently graded deliveries, mean score,
   actual known cost, observed duration, lexical relevance and stable identities. Unknown costs
   remain unknown. These comparisons do not establish causal superiority or statistical confidence.
6. With no matching observations, preserve the legacy choice when compatible. If its combination
   is excluded, recompute the same legacy algorithm over compatible specialists. Preserve
   abstenção when the remaining evidence is ambiguous; a capable generic child is represented by
   `selected: null`. If no generic or specialist combination can meet requirements, reject before
   execution. No specialist identity is fabricated.

No new historical cost or duration caps are introduced. Such caps would need a separate design
for collecting initial measurements and for separating selection policy from execution identity.
This implementation does not automatically explore unmeasured specialist/model combinations.

## Durable decision and verification

The existing immutable specialist binding stores `joint_decision` with version, basis, chosen
specialist/model/profile, effective tools, candidate summaries, exclusions and reasons.
Bases are `verified_joint_outcomes`, `legacy_fallback`, and `capability_filtered_fallback`.
Prepared model identity, profile and prompt remain frozen on replay. Configuration or trusted
host changes require a new call, rather than silently rerouting an existing call.

Candidate records contain tool/profile hashes and counts; the winner includes its effective tool
names. Routing summaries retain at most 16 result references and 16 mission IDs plus total counts
and full-history hashes. Statistical calculations still include every verified applicable sample.
Internal evidence hashing does not reuse the bounded model/binding JSON encoder.

For evaluated joint workers, start and stop observations must match the frozen capabilities.
Required tools must also be present in the actual child's known `runtime.callable_surface`, with
its schema hash. Direct exposure is checked against observed API tool schemas; deferred tools
require the actual callable surface and an observed `tool_call` bridge. Availability does not
prove that the worker used a tool or completed the task: the independent pinned evaluator checks
its output/artifacts. Callable-surface variants remain separate in the runtime fingerprint.

Ordinary and scoped delegation share candidate selection and continue through their existing
native execution paths. Evaluation does not automatically complete the enclosing mission.

## Practical limits

Stored scores are observational and task-family-specific; only independently graded deliveries
enter these rates. Missing or uncertain provenance, evaluator failures, transformed output and
unverified results cannot grant an advantage. Provider-reported identity is not an attestation of
model weights or an external tool's implementation. Growing history still requires verification
of applicable records; this change avoids repeated scans per combination but does not add a
persistent reputation cache or claim constant-time history queries.
