# Native ZIP evaluator probes — 2026-11-28

The published ZIP study protocol and independent grader were not relaxed. These
opt-in runs used fresh disposable profiles and the same `flat-probe` case with a
single one-byte `a.txt` archive member. They were probes of the native execution
path, not held-out learning measurements. The six-turn run loaded a temporary
copy of the evaluator with only `max_turns: 4` changed to `6`; that copy was not
promoted. Model sampling was not seeded, so the two 4B runs are not a paired
quality comparison.

| Model / context | Turn limit | Observed native execution | Outcome |
| --- | ---: | --- | --- |
| `qwen3.5:4b` | 4 | Four persisted terminal calls/results; first three Python commands failed, fourth created the exact manifest | CLI reported `max_iterations_reached(4/4)`; no task score; no learning claim |
| `qwen3.5:4b` | 6 | Six persisted terminal calls/results; all six Python commands failed | No manifest; `max_iterations_reached(6/6)`; no task score |
| `qwen38-unc-16k:latest` | 4 | Runtime rejected the 16,384-token context before any tool call; Nara requires at least 64,000 | No manifest, no score |
| `qwen38-unc-64k:latest` | 4 | 65,536-token context accepted; model used about 90 seconds without a terminal call | Evaluator subprocess timed out; no manifest, no score |
| `llama3.2:3b` | 4 | The 131,072-token, tool-capable model made five terminal calls, then returned text; `manifest.json` existed but was empty | CLI completed, independent grader scored 0.0 |

Evidence profiles, in row order:

- `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-native-zip-probe-5_spin8m`;
- `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-native-zip-6turn-2s7z7upb`;
- `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-native-zip-27b-probe-07jemmu2`;
- `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-native-zip-27b64k-probe-dfw004c6`;
- `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-native-zip-llama3b-probe-9dws55oz`.

The first two and fifth profiles contain `agent-tool-trace.json`, usage receipts
and persisted session messages. The fourth profile has a persisted session with
only a user and assistant message; the earlier timeout path did not archive its
trace. The merged timeout instrumentation addresses that missing diagnostic while
retaining the timeout as a failure without score. A repeat with the changed code
in `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-native-zip-timeout-check-ya8_yj5p`
confirmed a real 90-second timeout now archives an available session trace with
zero terminal calls and still assigns no task score. `qwen38-unc-64k:latest` occupied
about 21 GB with 28% CPU / 72% GPU according to `ollama ps`; it was stopped after
the run, as was the 4B model after its runs.

These probes do not justify a global turn-limit increase. The local 4B model
sometimes creates the file but makes repeated code errors. The 3B model
completed without a valid artifact. These are model selection and procedural
reliability questions. Next, compare frozen cases and
models under a predeclared latency budget, then rerun the full study and reserved
transfer with a route that can finish native work reliably. A correct file on a
partial or timed-out turn remains ungraded. VPS is a separate later step.
