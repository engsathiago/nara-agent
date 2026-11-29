# Local model comparison

`run_local.py` runs the Nara model benchmark in a disposable profile. For a
previously archived initial ZIP curriculum request, it freezes the same source,
instructions, schema and independent grader for every route:

```sh
scripts/nara-python -m evals.model_comparison.run_local \
  --curriculum-request /absolute/path/to/archived-initial-request.json \
  --current-curriculum-contract \
  --model qwen3.5:4b --model qwen38-unc-16k:latest \
  --request-timeout 300
```

`--request-timeout` sets the same per-call limit for all routes, from 1 to 600
seconds. It is frozen into the benchmark scope, so scores measured at different
budgets do not share a performance cohort. The total deadline grows with the
number of route/case cells, up to the benchmark's 3600-second cap. A timeout
is an unscored execution, not evidence of an incorrect curriculum.

The archived request must be an initial generation, not a correction. The
`--current-curriculum-contract` switch requires a v4 contextual request and
rebuilds instructions/schema from the current checkout while preserving the
archived source. A passing curriculum grader proves only the generated teaching
and exercises satisfy the frozen ZIP validator; it does not prove that a learner
improved on reserved tasks or that a native skill should be promoted.
