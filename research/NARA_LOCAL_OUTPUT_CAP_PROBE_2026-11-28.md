# Frozen local output cap and curriculum probe — 2026-11-28

The local model-comparison harness now places its frozen `max_tokens` budget in
`auxiliary.nara_model_benchmark.extra_body` for the installed Ollama endpoint.
The generic custom provider still leaves this choice to each configured endpoint.
A real `PluginLlm` request to a recording localhost server confirmed that a
1,536-token example was serialized as HTTP `max_tokens: 1536` with
`reasoning_effort: none`; invalid limits were rejected before profile creation.
This verifies serialization, not that Ollama honors the cap during inference.

The same archived ZIP curriculum source used in the preceding probe was run
through a new disposable profile with a frozen 2,048-token output ceiling, the
same initial-generation validators, and two locally installed routes. The
benchmark code revision was `f7a398c583b4a66dc9c63027ea28e7cd985ed739`.

- Profile: `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-live-model-comparison-wcgesatr`.
- Mission: `model-benchmark-7ab8203dc9e34cd4950a0ae1ff232b35`.
- Cohort: `be7f802dfa17acb96876816e806c9ce76138391aabcca57afe4570c17b04cc47`.
- Archived source request SHA-256:
  `2460c89809d5fb701f69af390bc34253f70ef2dfa3fc56da0ef3de4def15e35e`.
- Installed digests: `qwen3.5:4b` =
  `7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`;
  `qwen38-unc-16k:latest` =
  `3cd491879d8edb7e1a88e1f9fd23df2bc821c9424bf1590346606a3b9dc7db32`.

| Requested route | Recorded outcome | Total duration | Meaning |
| --- | --- | ---: | --- |
| `qwen3.5:4b` | Graded, score 0 | 29,105 ms | Its `api_methods` group was repeated across development, transfer and canary, violating split isolation. |
| `qwen38-unc-16k:latest` | `route_mismatch`, ungraded | 149,075 ms | Timed out after 120 s; the host returned a fallback response from `qwen3.5:4b`. |

The log records the larger-route timeout and fallback. Both returned responses
have 3,491 input and 495 output tokens, attributed to the 4B model. The timed-out
27B generation's token usage and quality are unknown. The shared 2,048-token cap
did not make that route finish within 120 seconds. The second row's duration
includes fallback and is not a successful 27B latency. The benchmark mission
completed its measurement, but no curriculum passed, no skill was promoted, and
no held-out learning gain was measured.

The four request/generation artifacts and the first route's evaluation artifact
were independently SHA-256 rehashed against their IDs. The grading evidence was
also rehashed. The report's `run.stdout` SHA-256 is
`dcdf8d86a9ca49982a5c0e2ce7a25a3596909e342d4b1b6cfd5def158ea8a2d7`.
Both models were initially unloaded and were unloaded after this run; `ollama ps`
was empty. This run establishes the observed failure at this budget, not a
ranking of model quality or a verified live server-side output limit. VPS work is
outside this local probe.
