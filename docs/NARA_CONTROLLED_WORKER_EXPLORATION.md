# Controlled native worker exploration

The measured dispatcher can keep the incumbent and append one deterministic unmeasured
specialist/model combination to a scoped terminal call. It uses the existing native executor,
mission leases and independent outcome evaluator. This is an opt-in experiment for reproducible
scoped inputs, not a general claim that a model or specialist improved.

Configure a category beneath `delegation.backends.nara-measured`:

```yaml
exploration:
  metrics:
    version: 1
    max_fraction: 0.25
    max_challengers: 1
```

The category also needs an `outcome_evaluators` contract, local scoped routes and a digest-pinned
container image. Candidate tools and worker profile must match the incumbent. The model and
specialist instructions are the declared experimental variables. Unknown execution capability,
missing rubric, unpinned image or no comparable unmeasured candidate keeps the original worker.

The mission store owns the quota. `B` is the number of distinct normal workers already admitted
through observed native leases; `E` is the number of reserved challengers. A reservation requires
`(E + 1) / (B + E + 1) <= max_fraction` and the mission-wide challenger cap. At 25%, three normal
admissions are needed before the first reservation. Workers in the current prepared call are not
future credits. The first reservation fixes the policy for the mission; category policies cannot
silently reset its limits. Reservations, including denials, are immutable and idempotent for the
parent session, tool call and original task index. Uncertain executions never refund a reservation.

Original tasks keep their indices; a challenger is appended at the end with trusted `execution_pair`
metadata. The host prepares a common durable memory snapshot, checks equal goal, original context,
profile, terminal image and execution budget, and runs both through the normal scoped worker path.
It provides snapshot and budget hashes on observed execution receipts. Oracle bytes remain private
to the evaluator.

Each delivery is independently graded and remains inspectable. A pair contributes to routing only
when both grades and their full artifact chains verify, their actual tool surfaces and execution
conditions match, and they join the same canonical reservation. Missing, failed or corrupted peers
exclude pair contributions. Existing unrelated ordinary observations remain available. The
`worker.comparison.verified` ledger event points to a result artifact with both result IDs, scores,
delta and the common snapshot/budget/rubric hashes. A positive delta on one case is a case-specific
observation, not broad competence or mission completion.

The execution budget uses native step, output and time limits. Unknown monetary cost remains
unknown. Exploration does not bypass one-shot child limits, create a separate scheduler, write
skills automatically, or authorize duplicate actions against a shared host environment.
