"""Controlled leader/model HTTP with real plugins, memory, AIAgent and Docker.

This proves routing and delivery, not model quality or a multi-agent speed gain.
"""

import argparse
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import threading

from evals.scoped_memory_workers.terminal import _office_matches, _office_mission, _office_state


LABELS = ["SYNTHETIC-ROUTED-PEAR-493", "SYNTHETIC-ROUTED-MINT-782"]
TEMPLATES = ["SYNTHETIC-DATA-SPECIALIST", "SYNTHETIC-PRICE-SPECIALIST"]
MODELS = ["fixture-reasoning", "fixture-context"]
PARENT_ONLY = "SYNTHETIC-ROUTED-PREFILL-286"
HOST_ONLY = "SYNTHETIC-ROUTED-HOST-951"
CALL_ID = "routed-dispatch"


def _catalog(home):
    root = home / "legiao" / "data"
    root.mkdir(parents=True)
    names = ["analista_dados", "precificacao"]
    summaries = ["planilha dashboard métricas", "preço margem"]
    rows = [{"id": name, "nome": name, "categoria": name, "resumo": summary,
             "pedido": summary, "orquestrador": False, "encadeia": []}
            for name, summary in zip(names, summaries)]
    (root / "agents.json").write_text(json.dumps({"schemaVersion": 1, "agents": rows}))
    prompts = [{"name": name, "description": summary,
                "instructions": f"{template}. Read the granted record and return its content exactly."}
               for name, summary, template in zip(names, summaries, TEMPLATES)]
    (root / "commands.json").write_text(json.dumps({"schemaVersion": 1, "commands": prompts}))
    return root


def _configure(home, url, image, docker_host):
    catalog = _catalog(home)
    routes = [{"provider": "custom", "model": model, "base_url": url,
               "capabilities": {"supports_tools": True, "supports_reasoning": i == 0,
                                "supports_vision": False, "context_window": 32000 * (i + 1)}}
              for i, model in enumerate(MODELS)]
    config = {
        "updates": {"check": False}, "models_dev": {"url": "http://127.0.0.1:9/api.json"},
        "skills": {"creation_nudge_interval": 0}, "memory": {"nudge_interval": 0},
        "plugins": {"enabled": ["mission_control"], "entries": {"mission_control": {
            "settings": {"legiao_path": str(catalog.parent)}}}},
        "delegation": {"backend": "nara-measured", "max_iterations": 4,
                       "max_concurrent_children": 2, "oneshot_max_children": 3,
                       "backends": {"nara-measured": {"routes": routes,
                           "scoped_terminal": {"image": image, "docker_host": docker_host}}}},
    }
    (home / "config.yaml").write_text(json.dumps(config))
    (home / "SOUL.md").write_text(HOST_ONLY)
    return catalog


def _parent(db, url):
    from run_agent import AIAgent
    return AIAgent(provider="custom", base_url=url, api_key="no-key-required", model="fixture-leader",
                   session_db=db, session_id="terminal-parent", platform="cli", max_iterations=4,
                   enabled_toolsets=["terminal", "delegation"], quiet_mode=True,
                   prefill_messages=[{"role": "user", "content": PARENT_ONLY}],
                   skip_background_review=True)


class ScriptedModels:
    def __init__(self, tasks, sentinel):
        self.tasks = tasks
        self.sentinel = sentinel
        self.observations = []
        self.errors = []
        self.arrived = set()
        self.both_started = threading.Event()
        self.lock = threading.Lock()
        self.issued = False

    def reply(self, body):
        try:
            if body.get("model") == "fixture-leader":
                if self.issued:
                    return {"role": "assistant", "content": "CONTROLLED-LEADER-FINISHED"}
                self.issued = True
                return {"role": "assistant", "content": "", "tool_calls": [{
                    "id": CALL_ID, "type": "function", "function": {"name": "delegate_task",
                    "arguments": json.dumps({"tasks": self.tasks})}}]}
            return self.worker(body)
        except Exception as exc:
            self.errors.append(str(exc))
            raise ValueError(str(exc)) from exc

    def worker(self, body):
        index = MODELS.index(body["model"])
        wire = json.dumps(body, ensure_ascii=False)
        names = {row["function"]["name"] for row in body.get("tools", [])}
        if names != {"terminal"} or TEMPLATES[index] not in wire or TEMPLATES[1-index] in wire:
            raise ValueError("specialist or tool scope differs from selected task")
        if PARENT_ONLY in wire or HOST_ONLY in wire or LABELS[1-index] in wire:
            raise ValueError("ungranted context reached child")
        results = [row for row in body["messages"] if row.get("role") == "tool"]
        if results:
            value = json.loads(results[-1]["content"])
            observed = json.loads(value["output"].strip())
            self.observations.append({"model": body["model"], **observed})
            return {"role": "assistant", "content": observed["label"]}
        with self.lock:
            self.arrived.add(index)
            if len(self.arrived) == 2:
                self.both_started.set()
        if not self.both_started.wait(20):
            raise ValueError("both workers did not reach inference concurrently")
        code = ("import json,pathlib; r=json.load(open('context.json'))['records']; "
                "print(json.dumps(dict(label=r[0]['content'],ids=[x['memory_id'] for x in r],host_absent="
                f"not pathlib.Path({str(self.sentinel)!r}).exists())))")
        return {"role": "assistant", "content": "", "tool_calls": [{"id": "read-grant",
            "type": "function", "function": {"name": "terminal",
                "arguments": json.dumps({"command": "python -c " + shlex.quote(code)})}}]}


def _tool_result(conversation):
    for row in conversation.get("messages", []):
        if row.get("role") == "tool" and row.get("tool_call_id") == CALL_ID:
            return json.loads(row["content"])
    raise ValueError("leader did not receive the joined delegation result")


def _remaining(docker_host, rows):
    from tools.environments.docker import find_docker
    count = 0
    for row in rows:
        if row.get("worker_id"):
            count += len(subprocess.check_output([find_docker(), "ps", "-aq", "--filter",
                "label=nara-task-id=scoped-" + row["worker_id"]],
                env=dict(os.environ, DOCKER_HOST=docker_host), timeout=5).split())
    return count


def run(home, image, docker_host):
    os.environ.update(NARA_HOME=str(home), HOME=str(home), NARA_SINGLE_QUERY_SESSION="1")
    from evals.mission_gateway_turn_gate.run import _model_server
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    from nara_state import SessionDB
    sentinel = home / "host-only.txt"
    sentinel.write_text(HOST_ONLY)
    store = TemporalMemoryStore(home / "memories" / "nara-temporal.db")
    ids = [store.add(label, memory_id=f"routed-record-{i}", layer="semantic", source_type="fixture",
                     source_ref="routed-development", status="active")["memory_id"]
           for i, label in enumerate(LABELS)]
    tasks = [{"goal": goal, "context": "Return only the exact content of your assigned record.",
              "execution": "scoped_terminal", "memory_ids": [ids[i]], "min_context": i * 64000}
             for i, goal in enumerate(["planilha dashboard métricas", "preço margem"])]
    models = ScriptedModels(tasks, sentinel)
    db = SessionDB(db_path=home / "state.db")
    db.ensure_session("terminal-parent", source="cli")
    parent = None
    with _model_server(models.reply, ollama_metadata={"model_info": {"general.architecture": "fixture"}}) as (url, calls):
        catalog = _configure(home, url, image, docker_host)
        _office_mission()
        try:
            parent = _parent(db, url)
            conversation = parent.run_conversation("Delegate the two record-reading tasks to their specialists.")
            first = _tool_result(conversation)
            count = len(calls)
            parent.close()
            parent = None
            prompts = json.loads((catalog / "commands.json").read_text())
            for prompt in prompts["commands"]:
                prompt["instructions"] = "CHANGED-CATALOG-MUST-NOT-REPLACE-FROZEN-CONTEXT"
            (catalog / "commands.json").write_text(json.dumps(prompts))
            parent = _parent(db, url)
            replay = json.loads(parent._invoke_tool("delegate_task", {"tasks": tasks}, "replay-turn", tool_call_id=CALL_ID))
            office = _office_state()
            store.reject(ids[0])
            revoked = json.loads(parent._invoke_tool("delegate_task", {"tasks": tasks}, "replay-turn", tool_call_id=CALL_ID))
            new_requests = len(calls) - count
        finally:
            if parent is not None:
                parent.close()
            db.close()
    rows = first.get("results", [])
    remaining = _remaining(docker_host, rows)
    observations = sorted(models.observations, key=lambda row: MODELS.index(row["model"]))
    passed = (len(rows) == len(observations) == 2 and not models.errors and models.both_started.is_set()
              and len({row.get("container_id") for row in rows}) == 2
              and all(row.get("status") == "completed" and row.get("summary") == LABELS[i]
                      and row.get("model") == MODELS[i] for i, row in enumerate(rows))
              and all(row["ids"] == [ids[i]] and row["host_absent"] for i, row in enumerate(observations))
              and all(row.get("replayed") and row.get("new_api_calls") == 0 for row in replay.get("results", []))
              and len(replay.get("results", [])) == 2 and new_requests == 0
              and revoked.get("results", [{}])[0].get("status") == "error"
              and _office_matches(office, rows) and remaining == 0)
    return {"fixture_passed": passed, "model_quality_measured": False, "first": first,
            "replay": replay, "revoked": revoked, "office": office, "observations": observations,
            "concurrent_first_requests": models.both_started.is_set(), "new_requests_after_restart": new_requests,
            "model_requests": len(calls), "remaining_containers": remaining, "errors": models.errors}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--docker-host", required=True)
    args = parser.parse_args()
    with os.fdopen(os.dup(1), "w") as output, tempfile.TemporaryDirectory(prefix="nara-routed-scope-proof-") as temporary:
        with redirect_stdout(sys.stderr):
            result = run(Path(temporary), args.image, args.docker_host)
        print(json.dumps(result, indent=2), file=output)
    raise SystemExit(0 if result["fixture_passed"] else 1)
