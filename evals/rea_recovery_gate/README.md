# REA B2 capture recovery gate

This gate uses the owned C fixture in `evals/reverse_engineering/fixture.c`.
It compiles a disposable binary and routes it through Nara's
`ReverseEngineeringLab`. Each capture has a durable Mission Store intent and
pending Receipt before the REA worker starts. The worker uses REA 6.7.0
`capture-process` with a five-second target scenario and bounded output.

Two crashes are injected after REA succeeds:

1. **Known result:** the worker atomically saves canonical REA Evidence, then
   exits with code 87 before settling the Receipt. A fresh coordinator
   reopens Mission Store, asks REA to parse and compare the Evidence with
   itself, verifies the binary hash and fixture output, stores the Evidence as
   a content-addressed Artifact, settles the Receipt `confirmed`, records an
   independent Verification and completes the mission.
2. **Unknown result:** the worker exits with code 88 after capture but before
   saving Evidence. The fresh coordinator has no authoritative observation.
   It settles the Receipt `unknown`, moves the mission to `needs_input` and
   reports `reconcile_required`. It does not run `capture-process` again or
   claim completion.

Each case is resumed twice from new service objects. The second resume must
leave the event count unchanged, and the capture-attempt counter must remain
one. The counter measures REA capture invocations, not arbitrary child
processes; REA's own process Evidence documents the target execution.

Run from the repository root with the locally installed REA 6.7.0 CLI:

```sh
python -m evals.rea_recovery_gate.run_gate \
  --root /private/tmp/nara-rea-recovery-run \
  --rea-cli /absolute/path/to/rea
```

The root must not exist. The worker keeps Swift/Clang module cache under that
root. On this Mac the REA process helper must run with process-spawn access;
inside the restricted sandbox it returns `spawn EPERM` and the gate stays
blocked. The runner has deadlines and terminates its worker process group if
the worker fails to exit.

Real local execution on 2026-11-29 passed:
`/private/tmp/nara-rea-recovery-live-20261129/result.json`. The known mission
completed with a confirmed receipt, one capture attempt and nine durable
events; the second resume left nine events. The unknown mission stayed in
`needs_input` with an unknown receipt, one attempt and six events; the second
resume left six events. The binary SHA-256 matched before and after both
captures.

REA provides a one-shot capture command and Evidence comparison, but no
continuation of an interrupted capture. This gate proves local recovery of
saved Evidence and fail-closed handling of missing Evidence. It does not prove
general B2 recovery for Android, firmware, remote processes or other target
effects, and it does not turn an unknown capture into a confirmed one.
