# ZIP study executor in a disposable Docker container

The macOS CLI exports `zip-manifest-docker` through `study-oracle-prepare`. The frozen historical evaluator source, compiler and truth function remain unchanged. The new protocol pins its generated scripts and records runtime revision, model, image digest, six iterations and a 105-second agent budget. The evaluator requires the local Colima nara-eval socket and the pinned image already present.

The supervisor transfers the fixture into a private container and reads the ZIP and manifest with the Docker daemon before teardown. The work directory is /opt/nara-eval in the disposable writable layer. In a development check the daemon could not copy a file from /workspace tmpfs even though it existed there. Collection bounds both elapsed time and bytes, accepts a single regular file, and parses the archive in memory. Baseline and candidate run through the same AIAgent and terminal dispatcher. Inference occurs on local HTTP, outside the network-disabled container.

## Development evidence

The controlled model exercised the exported transfer script through ProcessEvaluator. Its request offered one terminal schema and the next model turn received the marker printed by the container command. One terminal call produced one result. The grader matched the manifest and awarded 1.0. The evaluation artifact SHA-256 was `6addf4b9b11f2eb9c2063454b172d361d3c5f9e05a28290781c5e61309a7a675`. A separate short-deadline supervisor test killed a sleeping process, removed the tagged Docker container and verified absence with the daemon.

A first native Qwen attempt used an incomplete interpreter environment and stopped before grading. A second qwen3.5:4b development attempt using the Nara environment recorded four completed model responses and real terminal dispatches, including a shell syntax error. The worker exceeded its 110-second outer deadline and received no task score. The initial cleanup implementation timed out during container discovery, leaving a container which was identified by its unique task label and removed explicitly. The subsequent supervisor records the inspected container ID before inference, removes it directly on failure, and shares a seven-second deadline across cleanup calls. Docker unavailability can still prevent confirmed cleanup. No further Qwen attempt or historical panel was run. These observations establish the executor on a controlled development task; transfer, native-skill canary and learning gain remain unmeasured under this protocol.

The compact [development receipt](evidence/zip-docker-oracle-development-2026-11-30.json) includes the grader report, task identity, tool trace, image digest and cleanup observations.

The focused suites reported 22 existing ZIP oracle tests and eight bounded artifact parser tests passing. The live harness is `python -m evals.zip_docker_development <new-output-directory>`.
