# ZIP study diagnostics after v5

The v5 runner returned exit code 0 while the persisted job was `failed`.
`run_zip_study.py` printed the summary without checking its status. The runner
now returns nonzero unless both the worker process and job completed; it still
writes the summary first. A focused test checks success, job failure with a
zero worker exit, and worker failure with a completed job status.

The v5 source selection receipt had `failure_stage=generation` and only
`reason=ValueError`. During generation, `SourceSelection.run` intentionally
recorded only the exception class to avoid exposing source/model text. The
archived response was not available, so v5 cannot be classified retroactively
as a schema mismatch or adapter error.

For future runs, generation failures now include a fixed `failure_code`,
derived from known exception types/prefixes without writing the exception
message: `structured_schema_mismatch`, `unsupported_transport_route`,
`value_error_unclassified`, `timeout`, provider HTTP class, or
`other_generation_error`. The existing `reason` remains the exception class.
Tests inject a schema mismatch and an unrelated ValueError containing a
private marker, then verify the archived receipt has only the fixed code and
no marker. This adds diagnosis without weakening the fail-closed study gate.

No model call or ZIP panel rerun was performed for this correction. A future
v6 experiment needs fresh reserved cases, a frozen protocol and model before
inference; v5 results remain failed.
