# REA B2 controlled process gate

This executable gate uses Nara's `ReverseEngineeringLab` to route an owned native
fixture and binds the investigation to the compiled binary's SHA-256. It then
runs REA 6.7.0 `capture-process` on that same binary with a five-second timeout,
small output and process budgets, and filesystem observation. The gate passes
only when REA returns canonical process-capture Evidence with the matching
executable hash, expected output, clean exit, verified cleanup, no changed filesystem
effects, and no truncation. Source and binary hashes are checked again after
the capture. REA then parses and compares the captured Evidence with itself.
Terminal, interaction, exit and filesystem dimensions must be `unchanged`;
REA's known process sampling uncertainty is retained in `limitations`.
A direct local smoke run is recorded but **cannot** pass the gate
without REA Evidence.

Run from the repository root with an installed REA 6.7.0 CLI:

```sh
python -m evals.rea_live_gate.run_gate \
  --output-dir /private/tmp/nara-rea-b2-run \
  --rea-cli /absolute/path/to/rea
```

The output directory must not exist. `result.json` is the summary, and the raw
REA output stays beside it. Exit 0 means passed, 1 means a failed invariant,
and 2 means the REA provider or capture environment blocked the proof.

Observed on this Mac on 2026-11-29: REA 6.7.0 was present in the local npm
cache. Its first capture failed while writing the Swift/Clang cache under the
user home; the diagnostic also mentioned an SDK/compiler mismatch. Moving the
REA module cache into the isolated output directory cleared that compilation
failure. Capture inside the process sandbox then failed with `spawn EPERM`.
The same owned fixture outside that sandbox passed Nara routing, REA capture
and REA's Evidence self-comparison. The comparison reports terminal, input,
exit and filesystem as unchanged; process coverage is `unknown` because REA
samples process trees and cannot atomically bind a launched image to a digest.
Those limitations are in `result.json`. This is a **passed local B2 increment**,
not the complete B2 gate: interruption/recovery, Android/JADX and
firmware/Binwalk remain unproved or unavailable here. It does not establish
B3 reconstruction or any external-device runtime capability.
