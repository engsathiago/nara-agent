# ZIP source coverage and native study probes — 2026-11-28

Two opt-in local ZIP study jobs used the installed `qwen3.5:4b` model (digest
`7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`)
in disposable profiles. The first used merged revision
`aa8c8d8e1fe3d1b12a7f59e0eb4d2a424d824ce7`; the second tested local
revision `7b6268093b57df171e697e082e189ce3246a4046`, which experimentally
raised the ZIP evaluator from four to six turns. The latter revision was **not
promoted**: its live result did not improve completion.

The first research request included quoted `file_size`, `infolist` and `is_dir`
terms within `site:docs.python.org`. It acquired three sources. The selected
source projected five spans from a 48,000-character extraction, and its
`missing_required_terms` and `unavailable_required_terms` were both empty.
Another acquired page lacked `file_size` and `is_dir` and was ineligible for
selection. Thus the new coverage gate allowed a source with visible API evidence
and rejected the incomplete alternative. The presence of words does not prove
the source's claims; the independent validator still checked answers and cases.

| Job | Curriculum validation | Native execution | Reserved transfer | Outcome |
| --- | --- | --- | --- | --- |
| `study-job-5fb7ed4080ea06e7fa391316` | Score 1.0; answers `infolist()`, `is_dir()`, `file_size` | One development case scored 1.0 | Started, then agent hit `max_iterations_reached(4/4)` | Failed; no skill activated |
| `study-job-9e80d19dcfb6c6db89f88dbb` | Score 1.0; answers `infolist`, `is_dir`, `file_size` | First development case scored 0; second attempt hit `max_iterations_reached(6/6)` | Never started | Failed; no skill activated |

The second run used a fresh research result and a different generated curriculum,
so it is not a controlled before/after comparison of turn limits. In its scored
practice case, the archived model stdout claimed it had written `manifest.json`,
but the evaluator observed no manifest and assigned zero. A claim in text is not
an executed filesystem effect. The later turn-limit error received no task score.
Both jobs' worker processes exited normally while the **study jobs failed**.
Neither run measured an accepted held-out transfer or a longitudinal gain.

Profiles:

- `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-live-zip-study-9l0bxz2n`;
  work stdout SHA-256 `85bd2b7b41c2502d67f547f002770dd41419b3b46f16a45b6e0ccc32e046d082`.
- `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-live-zip-study-q88gxaiv`;
  work stdout SHA-256 `f0e525d9c087d88bc788fd14298fa85ed04e17661a570a71704163eccfadab93`.

The selection request, curriculum generation and curriculum validation artifacts
were rehashed against their content-addressed IDs in each profile. The scored
second-run practice artifacts were also rehashed. The selected sources and
source-context metadata remain in the profile receipts. `ollama ps` was empty
after cleanup. The next experiment should isolate native tool execution and
observe actual terminal calls and `manifest.json` creation before spending more
full-study runs or raising turn limits again. VPS remains a later separate step.
