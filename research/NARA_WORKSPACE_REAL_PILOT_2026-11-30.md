# Real local workspace pilot: incomplete after one valid specification delivery

One explicitly declared DEVELOPMENT attempt ran on 2026-11-30 using source
`8bd5ad706462d162a4d40074c17529d06a3eb8b2`, on main `1550ab4b3c70`.
It ended after 32.47 seconds. It did not complete the three-model gate or measure
learned allocation. [Immutable evidence manifest](evidence/workspace-real-pilot-2026-11-30/manifest.json)
records hashes of eleven byte-preserving compressed captures, including the original
plan, result, full bounded wire records and constructor-only diagnosis.

| Stage | Observed outcome |
|---|---|
| Specification, qwen3.5:4b, file tools | Three real chat requests; read granted memory, wrote spec.json, sealed delivery; independent specification comparison scored 1.0. |
| Implementation, qwen38-unc-16k:latest, terminal | Native route selected; worker failed before a chat request; no source delivery and no quality score. |
| Review, llama3.2:3b, file + terminal | Not started because the required source delivery was missing. |

The first worker used 12,110 aggregate prompt tokens (7,856 cached, 4,254 uncached)
and 186 output tokens across its three requests. Native outcome duration was 24.406
seconds; the stage's evaluator took 41 ms. Cost remains unknown. Ollama reported
4,412,249,632 bytes for the loaded qwen3.5 model; daemon RSS samples reached 30,048 KiB.
Those are different metrics, not a measured whole-system/GPU peak. The controlled
leader's synthetic token counts are excluded.

Both Office leases were released, the specification task was done, the implementation
task failed, and the mission remained running without final verification. No owned
worker container remained. Source and declared metadata were unchanged; the private
oracle marker was absent from all captured child requests. The executable private
CSV cases were never reached: only the specification comparison ran. Therefore this
attempt supplies no CSV converter-quality evidence.

## Concrete cause and observability limit

The alias `qwen38-unc-16k:latest` advertises a 16,384-token served context. Nara's native
`agent.agent_init._enforce_minimum_context` requires 64,000 tokens. A separate,
constructor-only diagnostic with the same model and constructor options reproduced
that explicit ValueError without calling `run_conversation` or generating tokens.
The plan correctly identified distinct weights and tool capability but missed this
additional runtime admission requirement. This was a preparation defect, not evidence
of out-of-memory, model incompetence or an Ollama inference failure.

Docker's retained events show the second container started, received its context and
input file with successful exec exits, then was stopped and destroyed. There was no
OOM event in that captured interval. Production's user-facing error was generic;
worker stderr had lived in a temporary directory that was removed after cleanup.
The diagnostic is evidence of the reproducible admission failure, not a recovered
traceback from the original worker process.

The unchanged raw classifier also reports `transport_complete=false` because the
actual Ollama endpoint returned 404 for `/api/v1/models`. The transparent proxy passed
that real response through, and native discovery continued via `/api/tags` and
`/v1/models`, both 200. This optional probe fallback is not an experimental proxy
rejection. It does not explain the second-stage failure, and correcting its label
would not make the overall incomplete run successful.

No production guard was weakened and no alias was silently replaced. A separately
declared revision may use the installed 64K alias of the same 27B weights after a
constructor preflight. Its larger context can still exceed this 24 GiB host's
practical memory/time limits; a failed load remains a valid inconclusive result.

## Explicit revision 3: 64K admitted, model response timed out

Source `f86c1a1dbec8af900ea142d233af9af2a98a1eaa` explicitly changed the second
alias to `qwen38-unc-64k:latest`, preserving its weight set and all task cases/budgets.
Eight offline tests and sixteen checks passed. A constructor-only preflight admitted
all three models (contexts 262144 / 65536 / 131072), without starting a conversation.
Its captured stderr includes an asynchronous logging warning after removal of the
third constructor's temporary directory; it did not prevent agent construction.
[Revision-3 evidence](evidence/workspace-real-pilot-v3-2026-11-30/manifest.json)
contains ten byte-preserving compressed captures. Revision 2 remains unchanged.

One authorized revised attempt ran for 179.38 seconds and remained **inconclusive**:

- qwen3.5:4b made three successful chat requests and delivered spec.json; independent
  specification comparison scored 1.0. Native usage: 12,250 prompt tokens (7,927 cached,
  4,323 uncached) and 264 output tokens. Cost is unknown.
- qwen38-unc-64k:latest received one actual chat request. The transparent recorder's
  110-second socket deadline expired after 110.16 seconds without response headers or
  body. Native worker outcome was indeterminate, with cleanup unconfirmed, after
  132.48 seconds. No delivered source or quality score exists for this stage.
- llama3.2:3b was not executed because there was no source artifact to review.

The final Ollama process sample did list the 27B model loaded: 21,939,670,216 total
bytes, 15,834,797,832 VRAM bytes, and context 65536. This shows it was loaded by that
sample; it neither proves OOM nor establishes why no response arrived within the
recorder's timeout. The nominal worker run budget was 100 seconds, but startup,
transport and cleanup produced a longer wall time. No general hard 100-second
whole-worker guarantee was demonstrated. The outer 900-second deadline did not fire.

The unchanged raw result reports six remaining-container observations: the harness
counted the same worker ID once per lifecycle hook, including heartbeats. A separate
exact-label inspection found **one unique owned container**, then removed it with
exit 0 and confirmed no matching container remained. `cleanup-followup.json` records
before/after independently; it does not rewrite the original unknown-cleanup result.
No unrelated container was selected or removed.

Source/metadata remained frozen, captured requests did not contain the private
oracle marker, and no model was silently replaced. The nine executable private CSV
cases were not reached. No competence or learning promotion is justified. This round
ended here, without additional models, experiments or retries.
