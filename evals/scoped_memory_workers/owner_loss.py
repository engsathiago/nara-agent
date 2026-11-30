"""Kill a scoped-worker supervisor during HTTP inference; verify cleanup and durable ambiguity."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit


GOAL = "Read your assigned record with the terminal and report its content."


def supervise(home, image, docker_host, port, mode):
    os.environ.update(HOME=str(home), NARA_HOME=str(home))
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    from nara_state import SessionDB
    from run_agent import AIAgent
    from tools import delegate_memory_reader as reader, delegate_scoped_terminal as terminal

    if mode == "first":
        store = TemporalMemoryStore(home / "memories/nara-temporal.db")
        store.add("SYNTHETIC-OWNER-LOSS", memory_id="fixture", layer="semantic", source_type="fixture",
                  source_ref="fixture", status="active")
        config = {"session_id": "owner-loss-parent", "backend": "ollama-local-terminal", "model": "fixture-local",
                  "terminal": {"image": image, "docker_host": docker_host},
                  "workers": {GOAL: {"toolsets": ["terminal"], "memory_ids": ["fixture"]}}}
        (home / "config.yaml").write_text(json.dumps({"delegation": {"scoped_memory_workers": config}}), encoding="utf-8")
    reader._OLLAMA_PORT = port
    original = terminal._supervise
    def observed(directory, request, *args):
        (home / "owned-task.json").write_text(json.dumps({"task_id": request["task_id"]}), encoding="utf-8")
        return original(directory, request, *args)
    terminal._supervise = observed
    db = SessionDB(db_path=home / "state.db")
    parent = AIAgent(provider="custom", base_url="http://127.0.0.1:1/v1", api_key="fixture",
                     model="fixture-parent", session_db=db, session_id="owner-loss-parent", platform="cli",
                     quiet_mode=True, skip_background_review=True)
    try:
        receipt = json.loads(parent._invoke_tool("delegate_task", {"goal": GOAL}, "turn", tool_call_id="crash-call"))
        (home / "replay.json").write_text(json.dumps(receipt), encoding="utf-8")
    finally:
        parent.close()
        db.close()


def run(home, image, docker_host):
    os.environ.update(HOME=str(home), NARA_HOME=str(home))
    from evals.mission_gateway_turn_gate.run import _model_server
    from tools.environments.docker import find_docker
    from tools.environments.local import served_profile_child_env
    import psutil

    arrived, release = threading.Event(), threading.Event()
    def reply(body):
        if {tool["function"]["name"] for tool in body.get("tools", [])} != {"terminal"}:
            raise ValueError("unexpected worker tool surface")
        arrived.set()
        release.wait(timeout=90)
        return {"role": "assistant", "content": "should never be delivered"}

    docker_env = {"PATH": os.defpath, "HOME": str(home), "DOCKER_HOST": docker_host,
                  "DOCKER_CONFIG": str(home / "docker-config")}
    executable = find_docker()
    proc, descendants = None, []
    with _model_server(reply, ollama_metadata={"model_info": {"general.architecture": "fixture"}}) as (url, calls):
        env = served_profile_child_env({"PATH": os.environ["PATH"], "PYTHONPATH": os.environ.get("PYTHONPATH", ""),
            "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"}, target_home=home, inherit_credentials=False)
        command = [sys.executable, "-m", "evals.scoped_memory_workers.owner_loss", "--child", str(home),
                   "--image", image, "--docker-host", docker_host, "--port", str(urlsplit(url).port)]
        with (home / "supervisor.log").open("wb") as log:
            try:
                proc = subprocess.Popen([*command, "--mode", "first"], env=env, stdout=log, stderr=log,
                                        start_new_session=True)  # detached-spawn: ok — this fixture kills its exact owned supervisor
                if not arrived.wait(timeout=60):
                    raise RuntimeError("worker did not enter controlled inference")
                task = json.loads((home / "owned-task.json").read_text(encoding="utf-8-sig"))["task_id"]
                select = [executable, "ps", "-aq", "--filter", "label=nara-task-id=" + task]
                before = subprocess.check_output(select, env=docker_env, timeout=5).split()
                if len(before) != 1:
                    raise RuntimeError("fixture requires one executing container")
                descendants = psutil.Process(proc.pid).children(recursive=True)
                proc.kill()
                proc.wait(timeout=5)
                deadline = time.monotonic() + 30
                while subprocess.check_output(select, env=docker_env, timeout=5).strip():
                    if time.monotonic() >= deadline:
                        raise RuntimeError("owner loss left its container")
                    release.wait(timeout=.2)
                removed_while_blocked = not release.is_set()
                _, alive = psutil.wait_procs(descendants, timeout=10)
                alive = [child for child in alive if child.status() != psutil.STATUS_ZOMBIE]
                request_count = len(calls)
                subprocess.run([*command, "--mode", "replay"], env=env, stdout=log, stderr=log,
                               timeout=30, check=True)
                receipt = json.loads((home / "replay.json").read_text(encoding="utf-8-sig"))
                row, = receipt["results"]
                passed = (removed_while_blocked and not alive and len(calls) == request_count
                          and row["status"] == "indeterminate" and row["new_api_calls"] == 0)
                return {"fixture_passed": passed, "container_id": before[0].decode(), "task_id": task,
                        "removed_while_model_response_blocked": removed_while_blocked,
                        "remaining_worker_processes": len(alive), "model_requests": len(calls), "replay": receipt}
            finally:
                release.set()
                if proc is not None and proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
                for child in descendants:
                    if child.is_running() and child.status() != psutil.STATUS_ZOMBIE:
                        child.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--docker-host", required=True)
    parser.add_argument("--child", type=Path)
    parser.add_argument("--port", type=int)
    parser.add_argument("--mode", choices=["first", "replay"])
    args = parser.parse_args()
    if args.child:
        supervise(args.child, args.image, args.docker_host, args.port, args.mode)
    else:
        with os.fdopen(os.dup(1), "w") as output, tempfile.TemporaryDirectory(prefix="nara-owner-proof-") as temporary:
            result = run(Path(temporary), args.image, args.docker_host)
            print(json.dumps(result, indent=2), file=output)
        raise SystemExit(0 if result["fixture_passed"] else 1)
