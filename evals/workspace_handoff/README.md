# Native scoped workspace handoff

This controlled development fixture drives the production `AIAgent` leader, Legião specialist
selection, `delegate_task`, scoped workspace Docker executor, canonical delivery manifests and
ordinary `ProcessEvaluator` pipeline. HTTP model responses are scripted; there are no real LLM
calls and no claimed learning, parallel speedup or general task-quality gain.

The sequential task builds a small CSV→JSON command-line importer:

1. A file specialist reads a granted public request and writes `spec.json`.
2. A terminal specialist reads that sealed delivery and writes `converter.py`.
3. After reconstructing the parent in the same session, a file+terminal specialist reads the
   delivered source, executes a public test and emits the source plus `report.json`.

Each stage uses a distinct configured model ID and real tool surface. The evaluator receives
only host-verified bytes for the current delivery. Its trusted process compares the specification,
then executes the delivered converter against private quoted/unicode, empty, malformed-column,
invalid-integer and nonfinite-number cases. Each subject execution runs in its own Docker container
with no host mounts or network, a read-only root and a temporary working directory. Only source
and the current input CSV are sent to that container; expected outputs remain in the evaluator.
The proof records Docker inspection and cleanup. This is a specific evaluator isolation path;
`ProcessEvaluator` itself is not a generic sandbox.

The gate also checks persisted replay without new HTTP calls, manifests or grading; modified,
revoked, partial and foreign-mission inputs must be rejected before worker inference. Restart
means the same durable session/mission identity. Transfer to a new session identity or another
mission requires an explicit authorization contract and is not implemented by this fixture.

Run after integrating the workspace v2 core and plugin:

```sh
PYTHONPATH=. <existing-runtime-python> -m evals.workspace_handoff.run \
  --output <new-evidence-directory> \
  --image <installed-python-image-pinned-by-digest> \
  --docker-host <explicit-local-daemon>
```

The output profile is synthetic and isolated. `result.json` contains the actual HTTP requests,
delivery receipts, lifecycle observations, process-evaluation inputs and checks. The harness never
writes the worker's final artifact directly; scripted model tool calls create it inside the worker.
A passing fixture establishes this integration path, not completion of the entire autonomous-team
requirement or a blind held-out evaluation of a real model.
