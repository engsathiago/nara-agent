"""Controlled ordinary delegation -> independent grading -> later-session routing.

No real model is called. Distinct synthetic cases establish plumbing, not a
comparable benchmark, universal model competence, or measured learning gain.
"""

import argparse
from contextlib import contextmanager, redirect_stdout
import copy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from unittest.mock import patch


CATEGORY = "synthetic_metrics"
MODELS = ["controlled-reasoning-32k", "controlled-context-64k"]
TEMPLATE = "SYNTHETIC-ORDINARY-METRICS-SPECIALIST"
CALL_ID = "ordinary-metrics-delegation"
PRIVATE_ORACLE = "SYNTHETIC-PRIVATE-ORACLE-NOT-FOR-MODEL-983"


@contextmanager
def _model_server(reply):
    from agent.memory_provider import spawn_context_thread
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            size = int(self.headers.get("Content-Length", "0"))
            if size > 1048576:
                self.send_error(413)
                return
            body = json.loads(self.rfile.read(size))
            if not isinstance(body.get("messages"), list):
                self.send_error(404)
                return
            calls.append(body)
            try:
                message = reply(body)
            except ValueError as exc:
                self.send_error(400, str(exc))
                return
            model = body["model"]
            finish = "tool_calls" if message.get("tool_calls") else "stop"
            delta = {"role": "assistant", "content": message.get("content") or ""}
            if message.get("tool_calls"):
                delta["tool_calls"] = [{"index": i, **tool} for i, tool in enumerate(message["tool_calls"])]
            usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
            if body.get("stream"):
                frames = [{"id": "controlled", "object": "chat.completion.chunk", "model": model,
                           "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                          {"id": "controlled", "object": "chat.completion.chunk", "model": model,
                           "choices": [{"index": 0, "delta": {}, "finish_reason": finish}], "usage": usage}]
                payload = b"".join(f"data: {json.dumps(frame)}\n\n".encode() for frame in frames) + b"data: [DONE]\n\n"
                content_type = "text/event-stream"
            else:
                payload = json.dumps({"id": "controlled", "object": "chat.completion", "model": model,
                                      "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                                      "usage": usage}).encode()
                content_type = "application/json"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = spawn_context_thread(target=server.serve_forever, name="worker-reputation-http")
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1", calls
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def _write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _configure(home, url):
    catalog = home / "legiao" / "data"
    catalog.mkdir(parents=True)
    _write(catalog / "agents.json", {"schemaVersion": 1, "agents": [{
        "id": "analista_dados", "nome": "analista_dados", "categoria": "dados",
        "resumo": "planilha dashboard métricas", "pedido": "planilha dashboard métricas",
        "orquestrador": False, "encadeia": []}]})
    _write(catalog / "commands.json", {"schemaVersion": 1, "commands": [{
        "name": "analista_dados", "description": "planilha dashboard métricas",
        "instructions": TEMPLATE + ". Read the synthetic input with terminal; return the integer sum."}]})
    evaluator = Path(__file__).with_name("evaluator.py").resolve()
    oracle = home / "private-oracle.json"
    _write(oracle, {"private_marker": PRIVATE_ORACLE})
    routes = [{"provider": "custom", "model": model, "base_url": url,
               "worker_profile": {"version": 1, "toolsets": ["terminal"], "max_iterations": 4},
               "capabilities": {"supports_tools": True, "supports_reasoning": index == 0,
                                "supports_vision": False, "context_window": 32000 * (index + 1)}}
              for index, model in enumerate(MODELS)]
    config = {"updates": {"check": False}, "models_dev": {"url": "http://127.0.0.1:9/api.json"},
              "skills": {"creation_nudge_interval": 0}, "memory": {"nudge_interval": 0},
              "tools": {"tool_search": {"enabled": "off"}},
              "terminal": {"backend": "local", "cwd": str(home), "timeout": 15},
              "plugins": {"enabled": ["mission_control"], "entries": {"mission_control": {
                  "settings": {"legiao_path": str(catalog.parent), "specialist_worker_profiles": {
                      "legiao:analista_dados": {"version": 1, "toolsets": ["terminal"], "max_iterations": 4}}}}}},
              "delegation": {"backend": "nara-measured", "max_iterations": 4,
                             "max_concurrent_children": 1, "oneshot_max_children": 1,
                             "backends": {"nara-measured": {"routes": routes,
                                 "outcome_evaluators": {CATEGORY: {
                                     "version": 1, "evaluator_path": str(evaluator),
                                     "sha256": hashlib.sha256(evaluator.read_bytes()).hexdigest(),
                                     "criterion": "exact-sum-v1", "pass_score": 1.0,
                                     "timeout_seconds": 10, "oracle_path": str(oracle)}}}}}}
    _write(home / "config.yaml", config)
    return catalog


class ControlledModels:
    def __init__(self):
        self.task = None
        self.issued = False
        self.observations = []

    def set_task(self, task):
        self.task, self.issued = task, False

    def reply(self, body):
        if body.get("model") == "controlled-leader":
            if self.issued:
                return {"role": "assistant", "content": "CONTROLLED-LEADER-FINISHED"}
            self.issued = True
            return {"role": "assistant", "content": "", "tool_calls": [{
                "id": CALL_ID, "type": "function", "function": {"name": "delegate_task",
                    "arguments": json.dumps({"tasks": [self.task]})}}]}
        if body.get("model") not in MODELS:
            raise ValueError("Unexpected controlled model")
        wire = json.dumps(body, ensure_ascii=False)
        if TEMPLATE not in wire:
            raise ValueError("Specialist instructions missing from child")
        names = {row["function"]["name"] for row in body.get("tools", [])}
        if names != {"terminal", "process_manage"}:
            raise ValueError("Child tool schema was not the fixed terminal profile")
        results = [row for row in body["messages"] if row.get("role") == "tool"]
        if results:
            result = json.loads(results[-1]["content"])
            if result.get("exit_code") != 0:
                raise ValueError("Synthetic terminal command failed")
            answer = result["output"].strip() if body["model"] == MODELS[1] else "0"
            self.observations.append({"model": body["model"], "terminal": result, "answer": answer})
            return {"role": "assistant", "content": answer}
        match = re.search(r"CASE_JSON: (.+) END_CASE_JSON", self.task["context"])
        payload = json.loads(match.group(1))
        code = "import json,pathlib; print(sum(json.loads(pathlib.Path(" + repr(payload["input_path"]) + ").read_text())['values']))"
        return {"role": "assistant", "content": "", "tool_calls": [{
            "id": "synthetic-sum", "type": "function", "function": {"name": "terminal",
                "arguments": json.dumps({"command": shlex.quote(sys.executable) + " -c " + shlex.quote(code)})}}]}


def _one(home, models, url, index, values, min_context=0, *, prefill=None):
    from evals.scoped_memory_workers.routed_live import _office, _office_state
    from nara_state import SessionDB
    from plugins.mission_control.ledger import ExperienceLedger
    from run_agent import AIAgent
    case_id, session_id, mission_id = (f"metrics-case-{index}", f"metrics-parent-{index}", f"metrics-mission-{index}")
    input_path = home / f"input-{index}.json"
    _write(input_path, {"values": values})
    payload = {"case_id": case_id, "values": values, "input_path": str(input_path)}
    task = {"goal": "planilha dashboard métricas", "context": "CASE_JSON: " + json.dumps(payload) + " END_CASE_JSON",
            "task_category": CATEGORY, "min_context": min_context}
    models.set_task(task)
    _office(session_id, mission_id)
    db = SessionDB(db_path=home / "state.db")
    db.ensure_session(session_id, source="cli")
    parent = AIAgent(provider="custom", base_url=url, api_key="no-key-required", model="controlled-leader",
                     session_db=db, session_id=session_id, platform="cli", max_iterations=4,
                     enabled_toolsets=["terminal", "delegation"], quiet_mode=True, skip_background_review=True,
                     prefill_messages=prefill)
    try:
        conversation = parent.run_conversation("Delegate the synthetic metrics task to its specialist.")
        joined = next((json.loads(row["content"]) for row in conversation.get("messages", [])
                       if row.get("role") == "tool" and row.get("tool_call_id") == CALL_ID), {})
        return {"case_id": case_id, "mission_id": mission_id, "session_id": session_id,
                "joined": joined, "office": _office_state(mission_id),
                "events": ExperienceLedger.open_default().events(mission_id)}
    finally:
        parent.close()
        db.close()


def _summaries():
    try:
        from plugins.mission_control.worker_performance import WorkerPerformance
    except ImportError:
        return {"available": False, "rows": []}
    return {"available": True, "rows": WorkerPerformance.open_default().summaries(CATEGORY)}


def _graded(run):
    return [row for row in run["events"] if row["kind"] == "worker.outcome.graded"]


def _proofs(runs):
    from plugins.mission_control.artifacts import ArtifactStore
    store = ArtifactStore.open_default()
    proofs = []
    for run in runs:
        for event in _graded(run):
            result = json.loads(store.read_bytes(run["mission_id"], event["payload"]["result_artifact_id"]))
            evidence = [json.loads(store.read_bytes(run["mission_id"], identity))
                        for identity in result["evidence_artifact_ids"]]
            proofs.append({"mission_id": run["mission_id"], "result": result, "evidence": evidence})
    return proofs


def _corruption(runs):
    from plugins.mission_control.artifacts import ArtifactStore
    store = ArtifactStore.open_default()
    saved = {}
    before = _summaries()
    try:
        for run in runs[1:]:
            event = _graded(run)[0]
            artifact = store.get(run["mission_id"], event["payload"]["result_artifact_id"])
            path = Path(artifact.location)
            saved[path] = path.read_bytes()
            path.write_bytes(saved[path] + b"\nSYNTHETIC-CORRUPTION")
        corrupt = _summaries()
    finally:
        for path, content in saved.items():
            path.write_bytes(content)
    restored = _summaries()
    models = {row["model"] for row in corrupt["rows"]}
    return {"before": before, "while_corrupt": corrupt, "restored": restored,
            "excluded_corrupt_model": MODELS[1] not in models and MODELS[0] in models,
            "restored_exactly": restored == before}


def _changed_contract(home, models, url):
    prior = len(models.observations)
    prefill_run = _one(home, models, url, 4, [13, 8],
                       prefill=[{"role": "user", "content": "SYNTHETIC-PARENT-PREFILL-REVISION"}])
    prefill_observed = models.observations[prior:]
    catalog = home / "legiao" / "data" / "commands.json"
    commands = json.loads(catalog.read_text())
    commands["commands"][0]["instructions"] += " SYNTHETIC-PROMPT-REVISION-TWO."
    _write(catalog, commands)
    prior = len(models.observations)
    changed = _one(home, models, url, 5, [19, 4])
    selected = models.observations[prior:]
    config_path = home / "config.yaml"
    original = config_path.read_bytes()
    try:
        config = json.loads(original)
        config["delegation"]["max_iterations"] = 3
        _write(config_path, config)
        config_history = _summaries()
    finally:
        config_path.write_bytes(original)
    return {"changed_prefill_run": prefill_run, "changed_prefill_observations": prefill_observed,
            "new_prefill_uses_capability_fallback": len(prefill_observed) == 1 and prefill_observed[0]["model"] == MODELS[0],
            "changed_prompt_run": changed, "changed_prompt_observations": selected,
            "new_prompt_uses_capability_fallback": len(selected) == 1 and selected[0]["model"] == MODELS[0],
            "changed_config_history": config_history,
            "changed_config_excludes_history": not config_history["rows"]}


def _run_sequence(home, models, url, calls, captured):
    from nara_cli import lifecycle
    from plugins.mission_control.learning_runner import ProcessEvaluator
    from plugins.mission_control.ledger import ExperienceLedger

    original = lifecycle.invoke_hook
    evaluate = ProcessEvaluator.__call__
    evaluator_calls = []

    def observe(name, *args, **kwargs):
        if name == "subagent_execution":
            captured.append(copy.deepcopy(kwargs))
        return original(name, *args, **kwargs)

    def observe_evaluation(self, candidate, case):
        evaluator_calls.append({"sha256": self.sha256, "case": copy.deepcopy(case)})
        return evaluate(self, candidate, case)

    with patch.object(lifecycle, "invoke_hook", side_effect=observe), patch.object(ProcessEvaluator, "__call__", observe_evaluation):
        first = _one(home, models, url, 1, [5, 12])
        second = _one(home, models, url, 2, [8, 14, 3], 64000)
        before_third = _summaries()
        third = _one(home, models, url, 3, [16, 7])
        stopped = [row for row in captured if row.get("phase") == "stop"]
        before = {"http": len(calls), "evaluator": len(evaluator_calls),
                  "events": ExperienceLedger.open_default().events(third["mission_id"])}
        if stopped:
            original("subagent_execution", **stopped[-1])
        replay = {"kind": "execution-observation replay; not task-execution replay",
                  "evaluator_calls_before_replay": before["evaluator"],
                  "new_http_requests": len(calls) - before["http"],
                  "new_evaluator_calls": len(evaluator_calls) - before["evaluator"],
                  "events_unchanged": ExperienceLedger.open_default().events(third["mission_id"]) == before["events"]}
        runs = [first, second, third]
        extras = {}
        if all(len(_graded(row)) == 1 for row in runs):
            extras = {"proofs": _proofs(runs), "corruption": _corruption(runs),
                      "changed_contract": _changed_contract(home, models, url)}
    return {"runs": runs, "before_third": before_third,
            "summaries": _summaries(), "http_requests": copy.deepcopy(calls),
            "execution_hooks": captured, "observations": models.observations,
            "evaluator_calls": evaluator_calls, "feedback_replay": replay, **extras}


def _passed(report):
    office = [run["office"] for run in report["runs"]]
    office_ok = all(len(row["tasks"]) == len(row["workers"]) == 1
                   and row["tasks"][0]["status"] == "done" and row["workers"][0]["status"] == "released"
                   and row["status"] == "running" and not row["verification_counts"] for row in office)
    proofs = report.get("proofs", [])
    grades_ok = [row["result"]["score"] for row in proofs] == [0.0, 1.0, 1.0]
    oracle_seen = all(row["evidence"][0]["oracle_received"] for row in proofs)
    replay = report["feedback_replay"]
    changed = report.get("changed_contract", {})
    corrupt = report.get("corruption", {})
    return (report["actual_routes"] == report["expected_routes"] and office_ok and grades_ok and oracle_seen
            and report["oracle_not_forwarded_to_children"] and replay["events_unchanged"]
            and replay["new_evaluator_calls"] == replay["new_http_requests"] == 0
            and replay["evaluator_calls_before_replay"] == 3 and len(report["evaluator_calls"]) == 5
            and corrupt.get("excluded_corrupt_model") and corrupt.get("restored_exactly")
            and changed.get("new_prefill_uses_capability_fallback")
            and changed.get("new_prompt_uses_capability_fallback") and changed.get("changed_config_excludes_history"))


def run(output):
    output.mkdir(parents=True, exist_ok=False)
    home = output / "profile"
    home.mkdir()
    os.environ.update(NARA_HOME=str(home), HOME=str(home), NARA_SINGLE_QUERY_SESSION="1")
    models, captured = ControlledModels(), []
    report = {"controlled_models": True, "real_llm_calls": 0, "learning_gain_measured": False,
              "benchmark_comparability_claimed": False, "expected_routes": [MODELS[0], MODELS[1], MODELS[1]],
              "runtime_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, timeout=15).strip()}
    try:
        with _model_server(models.reply) as (url, calls):
            _configure(home, url)
            report.update(_run_sequence(home, models, url, calls, captured))
        routes = [row["model"] for row in models.observations[:3]]
        grades = [[event for event in run["events"] if event["kind"] == "worker.outcome.graded"] for run in report["runs"]]
        child_requests = [row for row in report["http_requests"] if row.get("model") in MODELS]
        report["oracle_not_forwarded_to_children"] = bool(child_requests) and PRIVATE_ORACLE not in json.dumps(child_requests)
        report["oracle_check_boundary"] = "HTTP forwarding only; normal children retain host filesystem access"
        report.update(actual_routes=routes, grade_events=grades)
        report["fixture_passed"] = bool(_passed(report))
    except Exception as exc:
        logging.exception("Controlled worker reputation proof failed")
        report.update(error=f"{type(exc).__name__}: {exc}", execution_hooks=captured, fixture_passed=False)
    _write(output / "result.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        result = run(args.output.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["fixture_passed"] else 1)
