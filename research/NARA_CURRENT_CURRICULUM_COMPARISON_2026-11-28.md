# Current-contract ZIP curriculum comparison — 2026-11-28

The comparator kept the archived public ZIP source, objective and brief from the
previous trials, but rebuilt generator instructions and response schema from the
current checkout. Its frozen evaluator captured the current structural and ZIP
validators before inference. The model received no previous proposal or feedback.
This is an initial-generation test, not a full learning or transfer trial.

- Code revision: `3b15b4a2b3bdea4b3dbec25c590e09d71e6816b5`.
- Source request SHA-256: `2460c89809d5fb701f69af390bc34253f70ef2dfa3fc56da0ef3de4def15e35e`; the copied request was rehashed and matched.
- New protocol SHA-256: `69d11bd4e2a8188681953bbd4254f513ff106581487a0004256f31e4c996f14c`.
- Disposable profile: `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-live-model-comparison-v2tl1zdh`.
- Mission: `model-benchmark-e85498dad9e845b8bbab5af63b01efe0`; cohort: `f92ea982a1bd60ddce53e0569713d1ece7ac2b6b2ca3af19812a01bc37d88e1a`.
- Installed model: `qwen3.5:4b`, digest `7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`.
- Frozen local output request: 2,048 tokens. The previous HTTP recording-server test proved serialization, not Ollama's effective server-side limit.

The actual returned model was `qwen3.5:4b`; the route was graded after 33,197 ms.
It supplied three separate group IDs for development, transfer and canary, so
the group-leakage error seen in the preceding initial-generation runs did not
recur in this single sample. The frozen validator still scored the proposal
**0**: the first answer said `getinfo()` for the question asking which ZipFile
method returns member metadata records. The required answer is `infolist()`.
The other two answers were `is_dir` and `file_size`. The bounded source view
contained only five spans and **none contained `is_dir`**, even though `is_dir`
was a requested source-context term. The archived 17,949-character extracted
source also has zero occurrences of `is_dir` (versus two of `infolist` and one
of `file_size`), so selecting different spans from this extraction cannot fix
this missing fact. The second answer lacked direct support. This is a
source-acquisition/extraction coverage gap in addition to the first answer's
factual error. Returned usage was 3,561 input
and 503 output tokens, with unknown model-call price.

The two request/generation receipts, evaluation receipt, and grader evidence were
independently rehashed against their content-addressed IDs. Grader evidence:
`21b8cda0d94dbedf8741186ff8443be3d6adab7e98f689b60d5ce1bf9f8330d6`.
`run.stdout` SHA-256:
`a49da5a9a7ccb40be5eef90bedf17de805c304880de9a580707ffdc4181a8f2a`.
The model was initially unloaded and was unloaded after the owned test; `ollama ps`
was empty. No skill was admitted. One improved group assignment does not prove a
reliable generator or learned competence. A correction run must next show that
source acquisition supplies evidence for every required API term, then whether
grounded factual feedback repairs the answer without losing split independence, followed by
held-out transfer and native execution.
