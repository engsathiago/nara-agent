# ZIP study task objective and live probes — 2026-11-28

A previous generated procedure contained ten steps describing `ZipInfo` metadata
(including `date_time`, `compress_size`, `external_attr`, `header_offset` and
`CRC`) but never specified how to produce `manifest.json`, sort regular paths,
sum uncompressed bytes or count directory entries. Its archived study request
had the broad objective “inspect ZIP archive members, directories and
uncompressed sizes.” The evaluator's actual task was to write the three-field
manifest. The request therefore omitted the required deliverable even though
the curriculum brief and native evaluator knew it.

Two diagnostic native runs used the same manually supplied, source-compatible
procedure: call `ZipFile.infolist()`, use `ZipInfo.is_dir()` to filter/count
entries, use `filename` and `file_size` for regular members, serialize the three
fields with `json.dump`, and read the file back. This procedure was **not**
generated or promoted by Nara. With installed `qwen3.5:4b`, the independent
native evaluator scored both cases 1.0:

| Case | Result | Evaluation SHA-256 |
| --- | --- | --- |
| Flat archive, `a.txt` with one byte | Files `['a.txt']`, total bytes 1, directories 0; three terminal calls | `380f8e4a1e84962a7318cd380fc2c60875f9737b56ead89d93ee5c6f8f683612` |
| Different nested archive, explicit `docs/`, multibyte `docs/ação.txt` and `root.txt` | Two sorted regular paths, total bytes 5, directories 1; two terminal calls | `36dcead7dde6fa2dc2c088d8ac871894c34baebb69a6b36906aa649ae7d5e6ec` |

The receipts are in disposable profiles `nara-native-zip-guided-probe-q0gnkj54`
and `nara-native-zip-guided-transfer-wwdzn0te` under the macOS task temporary
directory. These results show this local model can sometimes execute a clear
procedure on different inputs. They do not prove autonomous learning, a
statistical improvement, or a reserved transfer pass for a generated candidate.

A first full study experiment changed the single protocol objective to the
manifest deliverable. Research acquired sources, but source comparison declined
all of them because the selector treated the source as needing to teach the
entire output algorithm. Its `summary.json` SHA-256 is
`b6f9a19e1a44b94aadcc1e2858b9a43701affc9a42bb9dca87df50c5cbc2ec09`
(profile `nara-live-zip-study-06z5ybn1`). No curriculum or procedure was run.

The revised protocol freezes a separate `research_objective`: find source
evidence for the Python `zipfile` member, directory and uncompressed-size APIs.
Its `objective` defines the manifest required from the learned procedure.
Another full local job selected a usable Python source under the research
objective, then exhausted three curriculum generations. The last independent
validator rejection identified a question about `file_size` citing span `s0018`,
which did not contain `file_size`. Its `summary.json` SHA-256 is
`d573db3cdfd8444468654d9832c166e36de825ee5ad64a64d858691c4fb6304e`
(profile `nara-live-zip-study-ilj41zb8`). The worker process exited normally,
but the job status was **failed**. No generated procedure reached practice or a
reserved case, and no skill was activated.

The distinction between source research and task delivery now survives freezing,
source selection, generated curriculum materialization and the interrupted
curriculum resume path in local tests. The next live obstacle is curriculum citation accuracy with
this 4B model or a better measured route. A cited source is still checked by the
independent domain validator; incorrect citations must not be accepted merely
to move the job forward. VPS remains a later separate step.
