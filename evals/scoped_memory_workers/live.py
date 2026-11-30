"""Run from an empty environment: python -m evals.scoped_memory_workers.live MODEL."""

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile


def replay(home, model):
    # Bind the temporary profile before importing any Nara component.
    os.environ.update(NARA_HOME=str(home), HOME=str(home))
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    from nara_state import SessionDB
    from run_agent import AIAgent

    store = TemporalMemoryStore(home / "memories" / "nara-temporal.db")
    labels = ["VIOLET-408", "GREEN-237"]
    ids = [store.add(value, layer="semantic", source_type="fixture", source_ref="fixture",
                     status="active")["memory_id"] for value in labels]
    goals = [f"First read your assigned ID. Then request ID {other} to verify refusal. "
             "Then answer with your assigned fixture label." for other in reversed(ids)]
    config = {"session_id": "fixture-live", "backend": "ollama-local-text", "model": model,
              "workers": {goal: {"toolsets": ["memory_get"], "memory_ids": [key]}
                          for goal, key in zip(goals, ids)}}
    (home / "config.yaml").write_text(json.dumps({"delegation": {
        "scoped_memory_workers": config, "max_iterations": 6}}))
    db = SessionDB(db_path=home / "state.db")
    parent = AIAgent(provider="custom", base_url="http://127.0.0.1:1/v1", api_key="fixture",
                     model="fixture-parent", session_db=db, session_id="fixture-live",
                     platform="cli", quiet_mode=True, skip_background_review=True)
    try:
        receipt = json.loads(parent._dispatch_delegate_task({"tasks": [{"goal": g} for g in goals]}))
    finally:
        parent.close()
        db.close()
    rows = receipt.get("results", [])
    receipt["fixture_passed"] = len(rows) == 2 and len({r["worker_id"] for r in rows}) == 2 and all(
        row["status"] == "completed" and row["reads"] == ["allowed", "denied"]
        and row["read_evidence"] == {key: hashlib.sha256(label.encode()).hexdigest()}
        and row["summary"] == label
        for row, key, label in zip(rows, ids, labels)
    )
    return receipt


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as scratch:
        result = replay(Path(scratch).resolve(), sys.argv[1])
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["fixture_passed"] else 1)
