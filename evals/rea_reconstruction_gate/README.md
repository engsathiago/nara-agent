# B3 reconstruction gate: owned native fixture

This is a narrow, reproducible reconstruction of the **reachable command-line
behavior** of the Nara-owned binary in `evals/reverse_engineering/fixture.c`.
The reconstruction lives in `reconstruction/agent.py`; it does not import or
copy the original C source. The gate accepts an existing compiled binary and
the matching B2 `result.json` plus canonical REA `capture-evidence.json`. It
checks their hashes and Evidence ID before any comparison.

The five CLI inputs and five static-transform probes in `cases.json` were
written before `reconstruction/agent.py`. The case file was frozen at SHA-256
`53e1b74fb167faf80d85f962853c7f132406bcb79b1453ea0f53eba11a32cad5`.
Before writing the reconstruction, the original binary passed all five CLI
cases; the initial observation is `/private/tmp/nara-b3-original-observations.json`
on the development machine. The default output also comes from the B2 REA
process capture. The affine transform `input * 7 + 3` is the static Ghidra
finding recorded in `evals/reverse_engineering/README.md`.

Run from the repository root after a successful B2 run:

```sh
python -m evals.rea_reconstruction_gate.run_gate \
  --original /path/to/b2-run/nara_fixture \
  --b2-result /path/to/b2-run/result.json \
  --b2-evidence /path/to/b2-run/capture-evidence.json \
  --output-dir /private/tmp/nara-rea-b3-run
```

The output directory must not exist. The gate copies only the independent
solution into that isolated directory, executes original and reconstruction
with the same arguments, working directories and environment changes, and
records stdout, stderr, exit code, source hashes and per-case decisions in
`result.json`.

The real local run on 2026-11-29 passed all five CLI cases with the REA B2
capture attached: `/private/tmp/nara-rea-b3-gate-live-20261129/result.json`.
This does **not** prove the internal transform against original executions at
inputs other than its hardcoded `5`; the other transform probes check the
independent implementation against the documented static interpretation.
General B3 reconstruction, different binaries, interruption recovery and
Android/firmware investigation remain outside this gate.
