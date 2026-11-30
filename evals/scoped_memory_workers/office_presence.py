"""Exercise a local Ollama worker and replay through the supervisor and the Office API."""

import json
import os
from pathlib import Path
import tempfile


def run(home):
    os.environ.update(NARA_HOME=str(home), HOME=str(home))
    from fastapi.testclient import TestClient
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    from nara_cli import web_server
    from nara_state import SessionDB
    from plugins.mission_control.contracts import Mission, MissionStatus
    from plugins.mission_control.store import MissionStore
    from run_agent import AIAgent

    goal = "Read your first assigned record and answer with its exact label only."
    sid = "office-scoped-parent"
    config = {"plugins": {"enabled": ["mission_control"]},
              "delegation": {"scoped_memory_workers": {"session_id": sid, "backend": "ollama-local-text",
                             "model": "qwen3.5:4b", "workers": {goal: {
                                 "toolsets": ["memory_get"], "memory_ids": ["fixture"]}}}}}
    (home / "config.yaml").write_text(json.dumps(config))
    memory = TemporalMemoryStore(home / "memories" / "nara-temporal.db")
    memory.add("SYNTHETIC-OFFICE-56", memory_id="fixture", layer="semantic", source_type="fixture",
               source_ref="fixture", status="active")
    missions = MissionStore.open_default()
    missions.create(Mission(mission_id="office-smoke", objective="Observe a scoped worker", completion_criteria=["proof"]))
    missions.transition("office-smoke", MissionStatus.PLANNED)
    missions.transition("office-smoke", MissionStatus.RUNNING)
    missions.bind_goal("office-smoke", {"session_id": sid})
    db = SessionDB(db_path=home / "state.db")
    parent = AIAgent(provider="custom", base_url="http://127.0.0.1:1/v1", api_key="fixture",
                     model="fixture-parent", session_db=db, session_id=sid, platform="cli",
                     quiet_mode=True, skip_background_review=True)
    try:
        def dispatch():
            return json.loads(parent._invoke_tool("delegate_task", {"goal": goal}, "fixture-task", tool_call_id="call"))
        initial = dispatch()
        replay = dispatch()
        with TestClient(web_server.app) as client:
            client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
            response = client.get("/api/plugins/mission-control/state")
            response.raise_for_status()
            row = next(m for m in response.json()["missions"] if m["mission_id"] == "office-smoke")
    finally:
        parent.close()
        db.close()
    first, = initial["results"]
    second, = replay["results"]
    passed = (first["status"] == "completed" and first["summary"] == "SYNTHETIC-OFFICE-56"
              and second.get("replayed") and second["worker_id"] == first["worker_id"]
              and row["tasks"] == [{"task_id": first["worker_id"], "status": "done"}]
              and len(row["workers"]) == 1 and row["workers"][0]["worker_id"] == first["worker_id"]
              and row["workers"][0]["status"] == "released" and row["verification_counts"] == {})
    return {"fixture_passed": passed, "initial": first, "replayed": second["replayed"],
            "office_tasks": row["tasks"], "office_workers": row["workers"], "mission_status": row["status"],
            "verification_counts": row["verification_counts"]}


if __name__ == "__main__":
    with os.fdopen(os.dup(1), "w") as output, tempfile.TemporaryDirectory() as temp:
        receipt = run(Path(temp).resolve())
        print(json.dumps(receipt, indent=2), file=output)
    raise SystemExit(0 if receipt["fixture_passed"] else 1)
