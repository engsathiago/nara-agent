# ZIP study: native turn budget and Markdown API names — 2026-11-28

A full local `qwen3.5:4b` study in a disposable Nara profile acquired Python
ZIP documentation, selected a source and accepted a generated curriculum on
its first generation. The candidate then scored 1.0 on the development case
through the real Nara terminal. The study stopped before transfer: the baseline
holdout one-shot used all four allowed terminal turns and exited with
`max_iterations_reached(4/4)`. The independent evaluator assigned **no score**
for that incomplete execution, and the job failed. This is not evidence of
reserved transfer gain or an activated native skill. The archived `study-jobs`
output has SHA-256
`b2d60413f2fe812f28bdfe31d4d8b7a33364680ed07392b1fe3e9946c3782cd6`
in disposable profile `nara-live-zip-citation-hgx1lav3`.

The oracle now allows six terminal turns, with a 105-second agent budget and
110-second subprocess cutoff under the existing 120-second evaluator cap. The
failure path still refuses to score an incomplete run. A first rerun with an
outer timeout above the supported cap was rejected at enqueue, so no evaluator
ran. The corrected rerun acquired different documentation pages and stopped
before curriculum because none of its bounded source views showed all three
required API names. Its `summary.json` SHA-256 is
`33fcc9daf868ae970907205a208cba511c33d13194f907970c12930e9b4ef457`
(profile `nara-live-zip-six-turns-su901cjq`).

That source exposed `is\_dir` in Markdown. The lexical projector treated the
escaped underscore as a word break and reported `is_dir` absent. Matching now
recognizes escaped underscores while retaining each original span, ID, offset
and quoted bytes. The ZIP teaching validator applies the same interpretation
to citations, but still requires an actual supporting supplied span. Two new
behavior tests were red before the change and green after it.

A second fresh acquisition after that fix selected different pages that lacked
`file_size` and `is_dir` in the bounded views. It was correctly rejected before
curriculum; `summary.json` SHA-256 is
`f7a8dec0b5957f1afaa8f6fb676821ba1f05d9b41eadc442151e04b2b4671e3f`
(profile `nara-live-zip-markdown-r990nyjq`). Thus the six-turn budget is locally
tested but has not yet completed a live reserved transfer. Source selection
and acquisition variability remain the next obstacle. No skill was promoted.
