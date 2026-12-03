# Phase 1 continuity fixture

WP-00 establishes the measurement baseline before Mission Control is implemented. Run:

```bash
scripts/nara-python -m evals.mission_continuity.baseline
```

The command probes the active `nara` executable and the real modules in this checkout. It reports
inherited substrate separately from the missing mission layer. `blocked` is the correct baseline
until WP-01 through WP-04 connect the required contracts; the runner never substitutes mocks or
empty success objects for those capabilities.

Use `--output <path>` for an atomic JSON receipt and `--strict` in a gate that should fail while a
required capability is absent. The fixture intentionally starts with a local file effect: it is
deterministic, hash-reconcilable and safe to fault immediately after the write.

The separate crash-window gate uses the real `write_file` tool and Mission Control's pre-tool
hook in a temporary `NARA_HOME`. After the tool returns but before the post-tool hook settles its
receipt, the parent sends `SIGKILL`. A fresh interpreter reads the destination, verifies its
SHA-256, settles the pending receipt through `ReceiptStore`, archives the file and independently
verifies the mission. It checks one write attempt and exactly one prepare/settle event. Run it with
`scripts/run_tests.sh tests/evals/mission_continuity/test_effect_crash.py`.

On gateway housekeeping after restart, Mission Control now marks a mission `needs_input` when a
pending receipt predates the new process, or an unknown receipt remains. It records a diagnostic
and waits for destination evidence. The crash-window gate proves that an explicit observation can
confirm the receipt and complete the mission; the gateway does not automatically replay or
confirm arbitrary external effects.

