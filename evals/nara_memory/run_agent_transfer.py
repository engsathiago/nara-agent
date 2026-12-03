"""Opt-in two-process Nara CLI memory-transfer gate with one local-model question.

The source is a synthetic, independently verified mission. A fresh CLI/gateway
session must receive it through the configured nara_temporal provider. The same
question is also asked in an empty disposable profile. No user data is read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

from evals.nara_memory.run_llm_transfer import PROTOCOL


_MARKER = "@@NARA_AGENT_TRANSFER@@"


def _configure(profile: Path, *, memory: bool) -> None:
    profile.mkdir(parents=True)
    config = (
        "model:\n  default: qwen3.5:4b\n  provider: custom\n"
        "  base_url: http://127.0.0.1:11434/v1\n"
    )
    if memory:
        import extensions.nara_temporal_memory.nara_temporal as provider_source

        plugin = profile / "plugins" / "nara_temporal"
        plugin.parent.mkdir(parents=True)
        shutil.copytree(Path(provider_source.__file__).parent, plugin)
        config += "memory:\n  provider: nara_temporal\n"
    (profile / "config.yaml").write_text(config, encoding="utf-8")


def _cli():
    from cli import NaraCLI

    cli = NaraCLI(model="qwen3.5:4b", toolsets=["memory"], provider="custom", api_key="ollama",
                  base_url="http://127.0.0.1:11434/v1", max_turns=2,
                  run_budget=90)
    if not cli._init_agent():
        raise RuntimeError("NaraCLI could not initialize its gateway agent")
    if not cli.session_id or cli.agent.session_id != cli.session_id:
        raise RuntimeError("CLI and gateway agent do not share the same session")
    return cli


def _seed(case: dict) -> dict:
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    from plugins.mission_control.artifacts import ArtifactStore
    from plugins.mission_control.contracts import Mission
    from plugins.mission_control.store import MissionStore
    from plugins.mission_control.verification import VerificationService

    cli = _cli()
    missions = MissionStore.open_default()
    mission_id = "agent-memory-transfer-seed"
    missions.create(Mission(mission_id=mission_id, objective="Record a synthetic approved code",
                            completion_criteria=["approved record persisted"],
                            session_id=cli.session_id))
    artifacts = ArtifactStore(missions, missions.path.parent / "artifacts")
    artifact = artifacts.put_bytes(mission_id, case["content"].encode(), producer_id="seed-worker")
    for status in ("planned", "running", "verifying"):
        missions.transition(mission_id, status)
    result = VerificationService(missions, artifacts).verify_artifact(
        mission_id, "approved record persisted", artifact.artifact_id,
        verifier_id="independent-seed-verifier", executor_id="seed-worker",
        verification_id="seed-verification",
    )
    if result.status.value != "pass":
        raise RuntimeError("synthetic source verification failed")
    missions.transition(mission_id, "completed")
    store = TemporalMemoryStore(Path(os.environ["NARA_HOME"]) / "memories" / "nara-temporal.db")
    fact = store.add(case["content"], layer="semantic", source_type="verified_mission",
                     source_ref=f"mission:{mission_id}", session_id=cli.session_id,
                     status="active")
    return {"mission_id": mission_id, "seed_session_id": cli.session_id,
            "memory_id": fact["memory_id"], "artifact_id": artifact.artifact_id}


def _ask(case: dict) -> dict:
    cli = _cli()
    question = case["query"] + " Responda somente o código. Se não souber, diga DESCONHECIDO."
    response = cli.chat(question) or ""
    home = Path(os.environ["NARA_HOME"])
    receipt_rows: list[tuple] = []
    provenance: list[dict] = []
    memory_db = home / "memories" / "nara-temporal.db"
    if memory_db.exists():
        with sqlite3.connect(memory_db) as conn:
            receipt_rows = conn.execute(
                "SELECT receipt_id, memory_ids_json FROM retrieval_receipts "
                "WHERE session_id = ? ORDER BY created_at", (cli.session_id,),
            ).fetchall()
            retrieved_ids = [item for _, encoded in receipt_rows for item in json.loads(encoded)]
            if retrieved_ids:
                marks = ", ".join("?" for _ in retrieved_ids)
                provenance = [dict(zip(("memory_id", "source_type", "source_ref", "session_id"), row))
                              for row in conn.execute(
                                  "SELECT memory_id, source_type, source_ref, session_id "
                                  f"FROM memories WHERE memory_id IN ({marks})", retrieved_ids,
                              )]
    api_content = []
    state_db = home / "state.db"
    if state_db.exists():
        with sqlite3.connect(state_db) as conn:
            api_content = [row[0] for row in conn.execute(
                "SELECT api_content FROM messages WHERE session_id = ? AND role = 'user' "
                "AND api_content IS NOT NULL", (cli.session_id,),
            )]
    return {"session_id": cli.session_id, "response": response,
            "receipt_ids": [row[0] for row in receipt_rows],
            "retrieved_ids": [item for _, encoded in receipt_rows for item in json.loads(encoded)],
            "provenance": provenance,
            "api_contains_receipt": any("retrieval_receipt=" in content for content in api_content),
            "api_contains_fact": any(case["content"] in content for content in api_content)}


def _child(phase: str, case: dict) -> None:
    os.chdir(Path(os.environ["NARA_HOME"]))
    outcome = _seed(case) if phase == "seed" else _ask(case)
    print(_MARKER + json.dumps(outcome, ensure_ascii=False))


def _run_child(phase: str, profile: Path) -> dict:
    env = {**os.environ, "NARA_HOME": str(profile)}
    completed = subprocess.run(
        [sys.executable, "-m", "evals.nara_memory.run_agent_transfer", "--child", phase],
        cwd=Path(__file__).resolve().parents[2], env=env, capture_output=True, text=True,
        check=False, timeout=150,
    )
    markers = [line[len(_MARKER):] for line in completed.stdout.splitlines() if line.startswith(_MARKER)]
    if completed.returncode or len(markers) != 1:
        raise RuntimeError(f"{phase} failed ({completed.returncode}): "
                           f"stdout={completed.stdout[-800:]} stderr={completed.stderr[-800:]}")
    return json.loads(markers[0])


def run(output: Path) -> dict:
    output = output.resolve()
    source = Path(__file__).resolve().parents[2]
    if output == source or source in output.parents or output.exists():
        raise ValueError("choose a fresh output outside the checkout")
    output.mkdir(parents=True)
    case = next(row for row in json.loads(PROTOCOL.read_text())["cases"] if row["id"] == "bridge")
    memory_profile, baseline_profile = output / "memory", output / "baseline"
    _configure(memory_profile, memory=True)
    _configure(baseline_profile, memory=False)
    seeded = _run_child("seed", memory_profile)
    transferred = _run_child("ask", memory_profile)
    baseline = _run_child("ask", baseline_profile)
    expected = case["expected"]
    proven = any(row["memory_id"] == seeded["memory_id"]
                 and row["source_type"] == "verified_mission"
                 and row["source_ref"] == f"mission:{seeded['mission_id']}"
                 and row["session_id"] == seeded["seed_session_id"]
                 for row in transferred["provenance"])
    passed = (seeded["seed_session_id"] != transferred["session_id"]
              and seeded["memory_id"] in transferred["retrieved_ids"]
              and proven
              and transferred["api_contains_receipt"] and transferred["api_contains_fact"]
              and transferred["response"].strip().upper() == expected
              and baseline["response"].strip().upper() == "DESCONHECIDO"
              and not baseline["receipt_ids"] and not baseline["api_contains_fact"])
    report = {"status": "passed" if passed else "blocked", "protocol_sha256": hashlib.sha256(PROTOCOL.read_bytes()).hexdigest(),
              "expected": expected, "seed": seeded, "with_memory": transferred,
              "without_memory": baseline,
              "limits": ["one synthetic fact and two local LLM calls", "no broad recall quality claim",
                         "provider and agent share one disposable profile; baseline uses an empty profile"]}
    (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--child", choices=("seed", "ask"))
    args = parser.parse_args()
    if args.child:
        case = next(row for row in json.loads(PROTOCOL.read_text())["cases"] if row["id"] == "bridge")
        _child(args.child, case)
        return 0
    if args.output is None:
        parser.error("--output is required")
    result = run(args.output)
    print(json.dumps({"status": result["status"], "result": str(args.output / "result.json")}, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
