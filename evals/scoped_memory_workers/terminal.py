"""Opt-in live Docker proof of grant delivery through the production delegation tool."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit


def _office_mission():
    from plugins.mission_control.contracts import Mission, MissionStatus
    from plugins.mission_control.store import MissionStore
    store = MissionStore.open_default()
    store.create(Mission(mission_id="terminal-grants", objective="Read separate records", completion_criteria=["proof"]))
    store.transition("terminal-grants", MissionStatus.PLANNED)
    store.transition("terminal-grants", MissionStatus.RUNNING)
    store.bind_goal("terminal-grants", {"session_id": "terminal-parent"})


def _office_state():
    from fastapi.testclient import TestClient
    from nara_cli import web_server
    with TestClient(web_server.app) as client:
        client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
        response = client.get("/api/plugins/mission-control/state")
        response.raise_for_status()
        row = next(row for row in response.json()["missions"] if row["mission_id"] == "terminal-grants")
        return {key: row[key] for key in ("tasks", "workers", "status", "verification_counts")}


def _parent(db, prefill):
    from run_agent import AIAgent
    return AIAgent(provider="custom", base_url="http://127.0.0.1:1/v1", api_key="fixture",
                   model="fixture-parent", session_db=db, session_id="terminal-parent", platform="cli",
                   prefill_messages=[{"role": "user", "content": prefill}],
                   quiet_mode=True, skip_background_review=True)


def _office_matches(office, results):
    identities = {row["worker_id"] for row in results}
    return (len(office["workers"]) == len(office["tasks"]) == 2
            and {row["worker_id"] for row in office["workers"]} == identities
            and {row["task_id"] for row in office["tasks"]} == identities
            and all(row["status"] == "released" for row in office["workers"])
            and all(row["status"] == "done" for row in office["tasks"])
            and office["status"] == "running" and not office["verification_counts"])


def run(home, image, docker_host):
    os.environ.update(NARA_HOME=str(home), HOME=str(home))
    from evals.mission_gateway_turn_gate.run import _model_server
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    from nara_state import SessionDB
    from tools import delegate_memory_reader as reader
    from tools.environments.docker import find_docker

    labels = ["SYNTHETIC-PLUM-517", "SYNTHETIC-LIME-824"]
    parent_only = "SYNTHETIC-PARENT-PREFILL-652"
    sentinel = home / "host-only.txt"
    sentinel.write_text("SYNTHETIC-HOST-ONLY-998", encoding="utf-8")
    store = TemporalMemoryStore(home / "memories" / "nara-temporal.db")
    ids = [store.add(label, memory_id=f"fixture-{i}", layer="semantic", source_type="fixture",
                     source_ref="fixture", status="active")["memory_id"] for i, label in enumerate(labels)]
    goals = [f"Inspect your assigned snapshot and report its label. Worker {i}." for i in range(2)]
    config = {"session_id": "terminal-parent", "backend": "ollama-local-terminal", "model": "fixture-local",
              "terminal": {"image": image, "docker_host": docker_host},
              "workers": {goal: {"toolsets": ["terminal"], "memory_ids": [key]} for goal, key in zip(goals, ids)}}
    (home / "config.yaml").write_text(json.dumps({"delegation": {
        "scoped_memory_workers": config, "max_iterations": 4}}), encoding="utf-8")
    _office_mission()
    observations = []
    parent = None
    cancel = [False]
    release_response = threading.Event()
    cancellation_waiting = threading.Event()

    def reply(body):
        if cancel[0]:
            parent.interrupt("controlled scoped worker cancellation")
            cancellation_waiting.set()
            release_response.wait(timeout=30)
            return {"role": "assistant", "content": "Cancelled fixture."}
        names = {row["function"]["name"] for row in body.get("tools", [])}
        if names != {"terminal"}:
            raise ValueError("worker received tools outside its grant")
        wire = json.dumps(body)
        if parent_only in wire or "SYNTHETIC-HOST-ONLY-998" in wire:
            raise ValueError("parent context reached worker")
        index = next(i for i in range(2) if f"Worker {i}." in wire)
        if labels[1-index] in wire:
            raise ValueError("sibling memory reached worker")
        results = [row for row in body["messages"] if row.get("role") == "tool"]
        if results:
            value = json.loads(results[-1]["content"])
            observed = json.loads(value["output"].strip())
            observations.append(observed)
            return {"role": "assistant", "content": observed["label"]}
        code = ("import json,pathlib; r=json.load(open('context.json'))['records']; "
                "print(json.dumps(dict(label=r[0]['content'], sibling_absent="
                + repr(ids[1-index]) + " not in [x['memory_id'] for x in r], host_absent=not pathlib.Path("
                + repr(str(sentinel)) + ").exists())))")
        return {"role": "assistant", "content": "", "tool_calls": [{"id": "terminal-call", "type": "function",
            "function": {"name": "terminal", "arguments": json.dumps({"command": "python -c " + shlex.quote(code)})}}]}

    db = SessionDB(db_path=home / "state.db")
    parent = _parent(db, parent_only)
    old_port = reader._OLLAMA_PORT
    try:
        with _model_server(reply, ollama_metadata={"model_info": {"general.architecture": "fixture"}}) as (url, calls):
            reader._OLLAMA_PORT = urlsplit(url).port
            def dispatch(identity):
                return json.loads(parent._invoke_tool("delegate_task", {"tasks": [{"goal": goal} for goal in goals]},
                                                     "fixture-turn", tool_call_id=identity))
            first = dispatch("first")
            replay = dispatch("first")
            office = _office_state()
            count = len(calls)
            store.reject(ids[0])
            revoked = dispatch("first")
            if len(calls) != count:
                raise RuntimeError("replay performed inference")
            cancel[0] = True
            cancelled = dispatch("cancel")
            cancelled_during_inference = cancellation_waiting.is_set() and not release_response.is_set()
            release_response.set()
            after_cancel = len(calls)
            parent.close()
            parent = _parent(db, parent_only)
            cancelled_replay = dispatch("cancel")
            if len(calls) != after_cancel:
                raise RuntimeError("cancelled worker reissued inference")
    finally:
        release_response.set()
        reader._OLLAMA_PORT = old_port
        parent.close()
        db.close()
    rows = first.get("results", [])
    passed = (len(rows) == 2 and len(observations) == 2 and len({row.get("container_id") for row in rows}) == 2
              and all(row["status"] == "completed" and row["summary"] == label
                      and row["read_evidence"] == {key: hashlib.sha256(label.encode()).hexdigest()}
                      for row, key, label in zip(rows, ids, labels))
              and all(row["sibling_absent"] and row["host_absent"] for row in observations)
              and all(row.get("replayed") and row["new_api_calls"] == 0 for row in replay["results"])
              and _office_matches(office, rows)
              and revoked["results"][0]["status"] == "error"
              and cancelled_during_inference
              and all(row.get("replayed") and row["new_api_calls"] == 0 for row in cancelled_replay["results"])
              and all(row["status"] == "error" for row in cancelled["results"]))
    all_rows = rows + cancelled["results"]
    docker_env = dict(os.environ, DOCKER_HOST=docker_host)
    remaining = []
    for row in all_rows:
        if row.get("worker_id"):
            remaining += subprocess.check_output([find_docker(), "ps", "-aq", "--filter",
                "label=nara-task-id=scoped-" + row["worker_id"]], env=docker_env, timeout=5).split()
    return {"fixture_passed": passed and not remaining, "first": first, "replay": replay, "office": office,
            "revoked": revoked, "cancelled": cancelled, "cancelled_replay": cancelled_replay, "observations": observations,
            "cancelled_during_inference": cancelled_during_inference,
            "remaining_containers": len(remaining), "model_requests": len(calls)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--docker-host", required=True)
    args = parser.parse_args()
    with os.fdopen(os.dup(1), "w") as output, tempfile.TemporaryDirectory(prefix="nara-terminal-grant-proof-") as temporary:
        result = run(Path(temporary), args.image, args.docker_host)
        print(json.dumps(result, indent=2), file=output)
    raise SystemExit(0 if result["fixture_passed"] else 1)
