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

## WP-05 integrated fixture

Run the deterministic fixture with a fresh root and an optional JSON receipt:

```sh
run_dir="$(mktemp -d)"
scripts/nara-python -m evals.mission_continuity.run_fixture \
  --root "$run_dir" --output "$run_dir/result.json"
```

A separate fixture worker writes the report and terminates before settling the
receipt. On macOS and Linux it sends itself `SIGKILL`, recorded as exit code
`-9`. On Windows it simulates the crash by exiting with code `86`. A fresh
Python interpreter checks the rebuilt mission projection and pending receipt,
reconciles the report by hash, runs the simulated browser probe (an HTML
parser), and reopens the content-addressed report for independent verification.
The JSON receipt includes the worker and recovery PIDs and asserts that the
report effect happened once.

This fixture uses a scripted file worker and simulated browser. The separate
file-effect gate below covers the real file tool and production effect hook,
and the browser-effect gate covers Chromium with a model. Gateway restart and
automatic continuation of an interrupted model turn require separate evidence.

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

## Browser effect after model process death

`run_model_browser_crash.py` exercises a different crash window. An `AIAgent`
with a cloud model requested chooses `browser_exec` to submit one form to a
loopback server. Fault injection pauses in `model_tools` **after the browser
tool returns and before its `post_tool_call` hook**. The parent confirms one
POST, sends `SIGKILL` to the model process group, and starts a fresh Python
interpreter against the same temporary `NARA_HOME`. The new process checks the
pending receipt, lets the Mission Supervisor move the mission to `needs_input`,
reads `/state` through Nara's browser, confirms the independent server count,
settles the original receipt and completes the mission with an artifact.

Run on macOS or Linux with Nara Chromium installed and an authorized Ollama
Cloud credential file:

```sh
NARA_CLOUD_PROBE_ENV_FILE=/caminho/privado/credenciais.env \
  scripts/run-in-nara-env scripts/nara-python \
  -m evals.mission_continuity.run_model_browser_crash \
  --output /private/tmp/nara-model-browser-crash-ensaio
```

Use a fresh output directory. `result.json`, `observed.json`, the isolated
Mission Store and `effect-worker.log` remain there. The model credential is
read only in memory and never written to these artifacts. Unit tests with a
loopback destination cover successful reconciliation, missing effect and an
unavailable recovery browser:

```sh
scripts/run_tests.sh tests/evals/mission_continuity/test_model_browser_crash.py
```

This gate proves one owned browser effect across a killed model process. It
does not kill the gateway, resume the interrupted LLM turn, reconcile arbitrary
sites automatically, or cover the complete three-surface mission after a crash.

For the canonical chat → Kanban → managed worker path with a real controlled
Chromium submission, gateway restart, destination reconciliation and one
replacement worker, run the browser gate in
`evals/mission_worker_gate/README.md`. That gate scripts model choices and
therefore does not replace this model-led selection experiment.

