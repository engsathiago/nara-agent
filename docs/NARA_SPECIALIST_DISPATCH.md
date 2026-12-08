# Specialist instructions at native delegation

With Mission Control loaded, a native `delegate_task` call resolves each task against
Legião and installed skills before child dispatch. It loads the complete instructions
of the selected candidate, verifies their SHA-256 against the resolver's selection,
and appends them to that child's context. The existing native delegation implementation
continues to create, route, track and finish children.

Configure the catalog in the active profile's `config.yaml`:

```yaml
plugins:
  entries:
    mission_control:
      settings:
        legiao_path: /absolute/path/to/Legiao-Local
        specialist_delegation: true
```

Automatic composition defaults to enabled when Mission Control is loaded. Set
`specialist_delegation: false` to retain ordinary delegation. Legacy
`plugins.mission_control.legiao_path` remains a fallback; an existing
`NARA_LEGIAO_HOME` override retains precedence. The catalog needs `data/agents.json`
and `data/commands.json`. Weak or ambiguous matches leave that task's context unchanged. The current lexical
resolver requires a score of at least 0.4 and an effective lead of at least 0.15
over the next candidate. These are heuristic abstention thresholds, not calibrated
probabilities or a semantic classifier. Single-goal
and task-list calls are supported; list/steer/stop controls are passed through.
Skill contexts also name the originating `SKILL.md` so relative references can be resolved.

Preparation is frozen per `(session_id, tool_call_id)` in the active profile's
`plugin-data/mission-control/specialist-bindings.db`. Replaying the same original
arguments returns the same instructions even if the catalog changes; different
arguments under that identity are a technical error. A new call can use a newer
catalog. The transaction serializes competing first preparations. The store contains
full prepared context and selected instructions, stays local with restricted file
permissions, and is not exported to external telemetry by this implementation.
Original parent tool-call arguments are not mutated. Without both stable IDs, a fresh
binding is created and cross-call replay is not promised.

A request or serialized binding above 1 MiB, storage errors, or a changed/corrupt
prompt hash returns the public pre-tool `error` directive. The tool fails before
execution, including in unrestricted authorization mode. This requires the host
support introduced in PR #75. Effect receipts/policy checks see the composed arguments.
Other independently registered hooks follow host ordering and may modify the same
keys; this binding records Mission Control preparation, not every later middleware result.

## Verified scope and remaining work

The runtime test loads the plugin through real discovery, runs a real parent AIAgent,
and inspects the child's HTTP request at a deterministic local provider. It verifies
selected instructions and original context reach the child, other specialists' prompts
do not, parent tool-call arguments remain unchanged, and a preparation failure is
reported without child dispatch. This proves wiring, not model quality or three-model
team performance.

The stored model recommendation is advisory. Actual model routing remains owned by
the configured delegation backend, including `nara-measured`.

The trusted backend route may now carry a versioned, reducing worker profile:

```yaml
worker_profile:
  version: 1
  toolsets: [file]
  max_iterations: 4
```

For `nara-measured`, put this block on an entry in
`delegation.backends.nara-measured.routes`. The child gets only listed toolsets
that its parent owns; MCP toolsets and delegation are not silently inherited.
Unknown parent toolsets, malformed profiles and unsupported versions refuse the
task. The iteration cap is the lower of the route value and global
`delegation.max_iterations`. This profile is trusted operator configuration,
not a model-supplied task parameter. A local-provider vertical test verifies a
real child HTTP request with only the selected tools; separate constructor
tests verify the iteration cap and refusal of tool elevation.

To bind a selected specialist automatically, enable `nara-measured` and map its
exact `source:id` in the Mission Control settings:

```yaml
delegation:
  backend: nara-measured
plugins:
  entries:
    mission_control:
      settings:
        specialist_worker_profiles:
          legiao:analista_dados:
            version: 1
            toolsets: [file]
            max_iterations: 4
```

The profile is operator configuration; Legião and skill metadata cannot grant
tools or change budgets. The pre-tool hook freezes the selected source, ID,
instruction hash and profile alongside an opaque per-task binding token. The
measured backend verifies that binding and the task text before routing the
child. A forged or corrupt binding refuses the task. If the selected model also
has a route-level profile, the child receives the intersection of toolsets and
the lower iteration cap. An unmapped specialist retains the route's existing
profile. A mapped specialist under another backend fails before dispatch.

The real parent-to-child local-provider test verifies instructions, hash and
restricted tool schema in the child request, plus refusal of a profile seeking
a tool unavailable to the parent. Cost limits, memory scope, varied-model
acceptance and explicit orchestrator authority remain open.


A check against the actual 91-agent Legião catalog found a weak-word false match
(backend/API development selected a data analyst). The abstention rule corrected
that case while retaining the analyst for spreadsheet/dashboard work. A pricing
query still retrieves the negotiation specialist; semantic suitability for financial
calculation has not been demonstrated. Broad selection-quality evaluation and an
intent-aware classifier remain open, separate from the proven dispatch wiring.
Evidence: `research/NARA_SPECIALIST_DISPATCH_2026-11-27.md`.

The Legião matcher now folds Portuguese accents and the related `-ência` /
`-ente(s)` forms for title and request matching. A local catalog check that
previously chose the e-commerce conversion specialist for “analise concorrentes
de uma loja de móveis” now chooses the competitor analyst. A checkout request
still selects e-commerce conversion; the unrelated stock-coverage example
still abstains. This only improves one lexical class. It does not establish
semantic routing quality for arbitrary requests or change skill/competence
matching.
