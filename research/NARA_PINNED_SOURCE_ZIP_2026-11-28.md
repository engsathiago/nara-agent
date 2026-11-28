# ZIP study with a preferred official source — 2026-11-28

Live ZIP studies repeatedly acquired search results from incomplete, historical
or translated Python documentation pages. Some bounded views lacked required
`infolist`, `is_dir` or `file_size` evidence and correctly stopped before a
curriculum. A study protocol can now freeze up to `max_sources` distinct HTTPS
`source_urls` within its allowed domains. Search still runs and is archived;
preferred URLs are extracted first, duplicates are removed, and source
selection still decides whether the acquired material is useful. The ZIP
oracle pins `https://docs.python.org/3/library/zipfile.html` as its first
candidate. The extraction window is bounded at 64,000 original characters;
the full tool response and the exact source window remain hashed and archived.

A fresh disposable-profile `qwen3.5:4b` run acquired the preferred canonical
page plus a historical Python page, selected a source and accepted a generated
curriculum after one correction. The first native development case then used
all six terminal turns and exited with `max_iterations_reached(6/6)`.
The independent evaluator assigned no task score. No reserved transfer case
ran and no skill was promoted. Its `summary.json` SHA-256 is
`0f1d4d34b156437a50bdbba9b59185e2e21d8360b8b56119bc569f582739341e`
(profile `nara-live-zip-pinned-pssw6kko`).

This proves the preferred source path reaches the curriculum gate in this run,
not that the local model learns reliably. The next blocker is the model's native
terminal efficiency on fresh cases. The existing evaluator continues to reject
incomplete sessions instead of interpreting an unverified file as success.
