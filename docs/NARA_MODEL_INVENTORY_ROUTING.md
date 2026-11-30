# Configured model inventory in native routing

The measured backend can discover its configured routes before creating a worker. It reuses
provider catalog methods and Ollama's native catalog/metadata probes; it does not perform inference,
install models, scan unconfigured endpoints, or change an already-running worker.

Enable it in the active profile's `config.yaml` (also editable through `nara config`):

```yaml
delegation:
  backend: nara-measured
  backends:
    nara-measured:
      inventory:
        version: 1
        timeout_seconds: 2
      routes:
        - provider: custom
          model: your-local-model:latest
          base_url: http://127.0.0.1:11434/v1
          catalog: ollama
          capabilities:
            supports_tools: true
            context_window: 32000
```

Inspect the active profile without inference using `nara mission model-inventory`. The command
returns an explicit disabled status with configuration guidance, or the same sanitized snapshot
used by delegation preparation. It does not create a worker or a binding.

Existing profiles without `inventory` retain their previous behavior and make no additional
catalog requests. Each route's optional `catalog` is `ollama` or `provider` (default). Use `ollama`
only for a configured native Ollama-compatible endpoint. `provider` calls the registered provider's
existing model-list method where supported; unavailable discovery remains unknown.

A bound snapshot records each configured route's `configured`, `listed`, `reachable`, `installed`
and `execution_verified` states. Unknown values are null. A model listed by a provider has not
thereby executed successfully. `execution_verified` remains unknown here; verified execution
continues to belong to the actual worker outcome pipeline. An Ollama remote/cloud stub is never
reported as a locally installed model. Native `/api/show` contributes declared tool/vision/reasoning
support and context; Modelfile runtime context takes precedence over training context.

A freshly observed missing Ollama model or confirmed connection refusal removes that route from
new choices. A provider's partial catalog, unsupported model endpoint, malformed response or
ambiguous failure does not establish that inference is unavailable. Such routes remain eligible
under their existing configured capabilities, with an explicit unknown diagnosis. Endpoint forms
that discovery cannot safely support likewise stay unknown rather than changing runtime semantics.

Preparation discovers a snapshot outside the binding database write transaction, then freezes the
winning snapshot in the existing specialist binding. Concurrent first preparations may perform
duplicate read-only catalog requests; the transaction rechecks the binding and discards a losing
observation. This guarantee concerns an initialized binding store; cold database WAL initialization
continues to use the existing shared SQLite helper and can report a retryable lock error under
concurrent first startup. Configuration changes during discovery are rejected before worker creation. Replays reuse the frozen route and snapshot without querying again. A new call
can observe removal or changed capabilities. Inventory timestamps are not configuration identity:
ordinary verified performance remains partitioned by the existing execution/configuration keys.
No credentials or raw endpoint query strings are stored in the inventory snapshot.

Fresh native requests are labelled separately from provider-defined catalog freshness, which may
be cached or unknown. Collection admits new probes for at most ten seconds, with a configured
per-request timeout; this is not a strict end-to-end network deadline. Catalog probes occur during
binding preparation, not in an autonomous polling loop. A direct backend invocation that bypasses
the preparation hook cannot silently ignore an enabled inventory requirement.

Validation uses controlled local HTTP catalogs and a real Nara leader/child/tool dispatch. Those
fixtures demonstrate plumbing and truthful state transitions; they do not measure an actual LLM's
quality, provider service availability in production, or classifier accuracy. Automatic task
classification remains a separate requirement.
