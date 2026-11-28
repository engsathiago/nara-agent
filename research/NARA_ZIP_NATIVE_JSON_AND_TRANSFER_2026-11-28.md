# ZIP native JSON and transfer probes — 2026-11-28

The previous full study stopped on native terminal turn exhaustion, leaving
baseline and candidate without a comparable result. A retained one-case trace
showed a more precise failure: `qwen3.5:4b` calculated the correct inventory and
sizes but redirected Python dictionary representation into `manifest.json`.
The CLI completed normally; independent `json.loads` could not parse the file,
so the task scored 0. The probe is in disposable profile
`nara-zip-native-trace-wrx1sjxb`.

The ZIP task prompt now states that `manifest.json` must be serialized as valid
JSON and parsed back. A new one-case run on the same development input scored
1.0 with normal CLI completion; `evaluation.json` SHA-256 is
`1b556fbf506c89bead353a7a06ffdda20024f2674d519d01d012a47ac981e433`
(profile `nara-zip-artifact-cap-ulsiddok`). This was a manually repeated
existing case, not held-out learning evidence.

A separate retained trace showed six completed terminal calls, a valid exact
manifest and a final summary after the CLI reported
`max_iterations_reached(6/6)`. The oracle now treats this deterministic turn
cap as a bounded task outcome when its tool-call trace has matching results,
the run was not interrupted or failed, and the independent evaluator can
inspect the ZIP and output. Exact artifact content scores 1; missing, invalid
or incorrect content scores 0. A timeout, incomplete trace, different exit
reason or changed source ZIP remains an unscored failure. The raw CLI usage
still records `completed: false` and exit code 2; the evaluator report marks
`turn_limit_scored_by_artifact` so this exception is auditable.

A fresh full study after that change reached reserved transfer. Its generated
candidate scored 1.0 on a development archive, but both baseline and candidate
scored 0 on a different reserved archive; mean gain 0, no skill promoted.
`summary.json` SHA-256:
`32e4f347d6e1c15f23abd66a3e8d318e36cd8861eef214825711a7d82a9b6e7c`
(profile `nara-live-zip-pinned-_fwxpnmx`). The development archive lacked an
explicit directory, so the validator now requires one and a nested regular
member before accepting a ZIP curriculum. This exercises both directory count
and nested paths without revealing reserved cases.

The next full study passed the stronger curriculum and development case. On its
new reserved archive, baseline and candidate both scored 1.0. Mean gain was
again 0; the skill stayed inactive. `summary.json` SHA-256:
`cccec277f868f6c0f03f37cd9acbd598b7c376f1fa5dca858bc95adafd76e5ba`
(profile `nara-live-zip-pinned-nj7pqr8k`). Both runs produced comparable native
scores and correctly refused promotion. They do **not** demonstrate
cross-session learning or reliable gain from a generated procedure.

A separate live run found that web extraction admitted 64,000 characters while
source comparison and study still capped input at 48,000; it failed before
curriculum. The caps are now aligned at 64,000, while the model context remains
a smaller bounded selection of original spans. The failed profile
`nara-live-zip-pinned-i2movigp` has `summary.json` SHA-256
`d544937f005b56fe439ab7337f42d8abfb653e48440d0bbad2df2d6796576fb0`.
