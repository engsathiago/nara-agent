# Real local CSV workspace pilot

This is one DEVELOPMENT observation of three local weight sets through native Nara
workspace delegation. The leader's HTTP replies are scripted; every child response
comes from the actual loopback Ollama daemon. No reference converter is supplied.

For a separate one-stage Ollama Cloud integration gate, run
`scripts/nara-python -m evals.workspace_handoff_live.cloud_one_stage --output
<fresh-directory> --image <digest-pinned-image> --docker-host <local-unix-socket>
--credential-file <private-env-file>`. The file must contain `OLLAMA_API_KEY`.
The harness keeps the key in a temporary profile secret scope, does not write it
into the route, report or config, and reuses the native mission/evaluator path.
It checks a real `spec.json` delivery, independent grade and no-call replay.
It is one worker, not a replacement for the three-model local pilot below.

Commit the checkout, then declare with `python -m evals.workspace_handoff_live.plan
--output <fresh-directory> --image <digest-pinned-image> --docker-host <explicit-socket>`.
The declaration checks installed manifests, distinct weight layer identities, native
metadata and listener ownership without generating tokens. Run `python -m evals.workspace_handoff_live.preflight --output <same-directory>`
to verify native construction without inference. Review `plan.json` and `preflight.json` before
executing `python -m evals.workspace_handoff_live.run --output <same-directory>`.
Never reuse an attempted directory. A source change requires a fresh declaration.

The operator configures file / terminal / file+terminal permissions to cover three
stages. Native routing still selects the model using its observed capabilities; no
capability is fabricated and no child model is substituted if unavailable. The three
models are qwen3.5:4b, qwen38-unc-64k:latest (27B), and llama3.2:3b. The 27B model may
not fit this host's available memory. Such a result stays inconclusive.

Each worker receives 4096 output tokens and 100 seconds, with native iteration limits
6 / 8 / 8. Iterations are not a strict HTTP request quota: normal finalization may
require another request. The transparent existing recorder has no experimental
request-count quota and captures at most 256 KiB per body. Truncation and chat transport
errors prevent a complete observation; raw records remain available.

Public specification → real spec.json → real converter.py → reviewed converter.py
and report.json are handed off through canonical manifests. Missing or partial
prerequisites stop downstream execution. Incorrect but complete artifacts can advance
so the reviewer has a chance to repair them. Nine predeclared private DEVELOPMENT
cases are evaluated independently in fresh isolated Docker containers using the
existing evaluator. These cases and plan stay on the host, outside worker filesystems;
there are no worker host mounts. The evaluator only forwards model-produced source
and each input CSV to its subject container, keeping expected outputs outside it.

`result.json` preserves native attempt/response model IDs, outputs, usage, grades,
Office state, pre/post-stage Ollama process metadata and daemon RSS samples. These
samples are not a continuous peak/GPU-memory measurement. Cost remains unknown.
Server-reported model IDs and installed weight manifests are not hardware attestation.
`wire.jsonl`, `progress.json` and `run.log` preserve failures. The outer supervisor
limits the attempt to 900 seconds; if it interrupts observation, evaluator cleanup
is explicitly unknown, and worker label counts cover only known worker containers.
The fixture never removes other processes' containers.

A complete observation can have zero quality scores. A timeout/incomplete delivery
is not assigned an invented zero score. This pilot does not measure learned allocation,
claim general model competence, or close the full three-specialist learning gate.

Revision 3 explicitly replaces the incompatible 16K alias after the archived revision-2
admission failure. It keeps the same weights, cases and budgets, with a declared 64K
context and native constructor preflight. Optional metadata HTTP failures are retained
separately from chat transport status; no original result is rewritten.
