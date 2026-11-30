"""Scoped automatic exploration with real Docker/tools/graders and controlled HTTP.

Three real baseline starts earn mission-wide credit. A fourth identical request
may append one challenger; the incumbent remains the original result. No prompt,
context-capacity requirement or model-facing candidate ID forces the alternative.
"""

import argparse
from contextlib import redirect_stdout
import copy
import hashlib
import json
import logging
import os
from pathlib import Path
import shlex
import subprocess
import sys
from unittest.mock import patch

from evals.automatic_exploration.http_fixture import model_server
from evals.worker_reputation.run import _write


MODELS = ["explore-incumbent", "explore-challenger"]
CATEGORY = "synthetic_scoped_exploration"
GOAL = "planilha dashboard métricas"
TEMPLATE = "SYNTHETIC-EXPLORATION-METRICS-READER"
PARENT_ONLY = "SYNTHETIC-EXPLORATION-PARENT-731"
HOST_ONLY = "SYNTHETIC-EXPLORATION-HOST-249"
ORACLE_ONLY = "SYNTHETIC-EXPLORATION-PRIVATE-ORACLE-563"
VALUES = {"primary": [12, 19, 7], "next": [6, 15, 24]}


def _configure(home, url, image, docker_host, scenario):
    catalog = home / "legiao" / "data"
    catalog.mkdir(parents=True)
    _write(catalog / "agents.json", {"schemaVersion": 1, "agents": [{
        "id": "metrics_reader", "nome": "Planilha Dashboard Métricas", "categoria": "métricas",
        "pedido": GOAL, "resumo": GOAL, "orquestrador": False, "encadeia": []}]})
    _write(catalog / "commands.json", {"schemaVersion": 1, "commands": [{
        "name": "metrics_reader", "description": GOAL,
        "instructions": TEMPLATE + ". Read only granted records using terminal and return the numeric total."}]})
    oracle = home / "oracle.json"
    _write(oracle, {"private_marker": ORACLE_ONLY, "values": VALUES})
    evaluator = Path(__file__).with_name("evaluator.py").resolve()
    routes = [{"provider": "custom", "model": model, "base_url": url,
               "worker_profile": {"version": 1, "max_iterations": 4,
                                  "toolsets": ["file"] if scenario == "incompatible" and i == 1 else ["terminal"]},
               "capabilities": {"supports_tools": True, "supports_reasoning": i == 0,
                                "supports_vision": False, "context_window": 65536}}
              for i, model in enumerate(MODELS)]
    config = {"updates": {"check": False}, "models_dev": {"url": "http://127.0.0.1:9/api.json"},
              "skills": {"creation_nudge_interval": 0}, "memory": {"nudge_interval": 0},
              "tools": {"tool_search": {"enabled": "off"}},
              "plugins": {"enabled": ["mission_control"], "entries": {"mission_control": {"settings": {
                  "legiao_path": str(catalog.parent), "specialist_worker_profiles": {
                      "legiao:metrics_reader": {"version": 1, "toolsets": ["terminal"], "max_iterations": 4}}}}}},
              "delegation": {"backend": "nara-measured", "max_iterations": 4,
                             "max_concurrent_children": 2, "oneshot_max_children": 5,
                             "backends": {"nara-measured": {"routes": routes,
                                 "scoped_terminal": {"image": image, "docker_host": docker_host},
                                 "exploration": {CATEGORY: {"version": 1, "max_fraction": 0.25, "max_challengers": 1}},
                                 "outcome_evaluators": {CATEGORY: {"version": 1,
                                     "evaluator_path": str(evaluator), "sha256": hashlib.sha256(evaluator.read_bytes()).hexdigest(),
                                     "criterion": "fixed-scoped-integer-total-v1", "pass_score": 1.0,
                                     "timeout_seconds": 10, "oracle_path": str(oracle)}}}}}}
    _write(home / "config.yaml", config)
    (home / "SOUL.md").write_text(HOST_ONLY)
    (home / "host-only.txt").write_text(HOST_ONLY)


def _memories(home):
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    store = TemporalMemoryStore(home / "memories" / "nara-temporal.db")
    records = {}
    for identity, values in VALUES.items():
        content = json.dumps({"values": values, "unit": "items"})
        row = store.add(content, memory_id="exploration-" + identity, layer="semantic", source_type="fixture",
                        source_ref="automatic-exploration-development", status="active")
        records[identity] = {"memory_id": row["memory_id"], "content": content}
    return records


def _task(identity, record):
    return {"goal": GOAL, "context": f"CASE_ID: {identity}. Read /opt/nara-worker/context.json. "
            "It has records[].content; content is a JSON string containing values. Sum values and return only the integer.",
            "execution": "scoped_terminal", "memory_ids": [record["memory_id"]],
            "task_category": CATEGORY, "required_tools": ["terminal"]}


class ControlledModels:
    def __init__(self, scenario, home):
        self.scenario, self.home = scenario, home
        self.observations, self.calls_issued = [], []
        self.task, self.call_id, self.issued = None, None, False

    def begin(self, task, call_id):
        self.task, self.call_id, self.issued = task, call_id, False

    def reply(self, body):
        if body["model"] == "exploration-leader":
            if self.issued:
                return {"role": "assistant", "content": "CONTROLLED-LEADER-RECEIVED-RESULT"}
            self.issued = True
            self.calls_issued.append({"call_id": self.call_id, "task": copy.deepcopy(self.task)})
            return {"role": "assistant", "content": "", "tool_calls": [{"id": self.call_id,
                "type": "function", "function": {"name": "delegate_task", "arguments": json.dumps({"tasks": [self.task]})}}]}
        wire = json.dumps(body, ensure_ascii=False)
        tools = {row["function"]["name"] for row in body.get("tools", [])}
        if body["model"] not in MODELS or tools != {"terminal"} or TEMPLATE not in wire:
            raise ValueError("Unexpected scoped child model, specialist or tools")
        if any(marker in wire for marker in (HOST_ONLY, PARENT_ONLY, ORACLE_ONLY)):
            raise ValueError("Unforwarded synthetic context reached the scoped child")
        results = [row for row in body["messages"] if row.get("role") == "tool"]
        if results:
            result = json.loads(results[-1]["content"])
            if result.get("exit_code") != 0:
                raise ValueError("Scoped fixture terminal failed")
            observed = json.loads(result["output"])
            if self.scenario == "failure" and body["model"] == MODELS[1]:
                raise ValueError("Declared synthetic challenger failure after its actual terminal read")
            answer = str(observed["total"]) if body["model"] == MODELS[1] else "0"
            self.observations.append({"model": body["model"], "answer": answer, "terminal": observed})
            return {"role": "assistant", "content": answer}
        code = ("import json,hashlib,pathlib; rows=json.load(open('/opt/nara-worker/context.json'))['records']; "
                "raw=rows[0]['content']; data=json.loads(raw); print(json.dumps(dict(total=sum(data['values']),"
                "values=data['values'],ids=[r['memory_id'] for r in rows],content_sha256=hashlib.sha256(raw.encode()).hexdigest(),"
                f"host_marker_absent=not pathlib.Path({str(self.home / 'host-only.txt')!r}).exists())))")
        return {"role": "assistant", "content": "", "tool_calls": [{"id": "read-granted-input",
            "type": "function", "function": {"name": "terminal", "arguments": json.dumps({"command": "python -c " + shlex.quote(code)})}}]}


def _parent(db, url, session):
    from run_agent import AIAgent
    return AIAgent(provider="custom", base_url=url, api_key="no-key-required", model="exploration-leader",
                   session_db=db, session_id=session, platform="cli", max_iterations=4,
                   enabled_toolsets=["terminal", "delegation"], quiet_mode=True, skip_background_review=True,
                   prefill_messages=[{"role": "user", "content": PARENT_ONLY}])


def _credit(mission_id):
    from plugins.mission_control.store import MissionStore
    return copy.deepcopy(MissionStore.open_default().get(mission_id).to_dict().get("worker_exploration", {}))


def _joined(conversation, call_id):
    return next((json.loads(row["content"]) for row in conversation.get("messages", [])
                 if row.get("role") == "tool" and row.get("tool_call_id") == call_id), {})


def _events(mission_id):
    from plugins.mission_control.ledger import ExperienceLedger
    return ExperienceLedger.open_default().events(mission_id)


def _replay(parent, task, call_id, mission, http, evaluations):
    before = {"http": len(http), "evaluations": len(evaluations), "credit": _credit(mission), "events": _events(mission)}
    result = json.loads(parent._invoke_tool("delegate_task", {"tasks": [task]}, "replay-turn", tool_call_id=call_id))
    return {"joined": result, "new_http": len(http) - before["http"],
            "new_evaluations": len(evaluations) - before["evaluations"],
            "credit_unchanged": _credit(mission) == before["credit"], "events_unchanged": _events(mission) == before["events"]}


def _run_steps(home, url, models, http, records, evaluations):
    from evals.scoped_memory_workers.routed_live import _office, _office_state
    from nara_state import SessionDB
    db = SessionDB(db_path=home / "state.db")
    session, mission = "exploration-primary-session", "exploration-primary-mission"
    db.ensure_session(session, source="cli")
    _office(session, mission)
    parent, steps = _parent(db, url, session), []
    task = _task("primary", records["primary"])
    try:
        for index in range(4):
            call_id = f"exploration-step-{index}"
            models.begin(task, call_id)
            conversation = parent.run_conversation("Execute the granted metrics task.")
            steps.append({"call_id": call_id, "joined": _joined(conversation, call_id), "credit": _credit(mission)})
        from agent.delegation_environment import execution_snapshot
        from agent.conversation_loop import _restore_or_build_system_prompt
        original_environment = execution_snapshot(parent)[0]
        replay = _replay(parent, task, steps[-1]["call_id"], mission, http, evaluations)
        parent.close()
        parent = _parent(db, url, session)
        parent._build_system_prompt()
        fresh_environment = execution_snapshot(parent)[0]
        _restore_or_build_system_prompt(parent, None, db.get_messages_as_conversation(session))
        restored_environment = execution_snapshot(parent)[0]
        restarted = _replay(parent, task, steps[-1]["call_id"], mission, http, evaluations)
        restarted.update(original_environment=original_environment, fresh_environment=fresh_environment,
                         restored_environment=restored_environment)
        first_office, first_events, final_credit = _office_state(mission), _events(mission), _credit(mission)
        parent.close()
        session2, mission2 = "exploration-next-session", "exploration-next-mission"
        db.ensure_session(session2, source="cli")
        _office(session2, mission2)
        parent = _parent(db, url, session2)
        next_task = _task("next", records["next"])
        models.begin(next_task, "exploration-next-0")
        conversation = parent.run_conversation("Execute the granted metrics task.")
        following = {"joined": _joined(conversation, "exploration-next-0"), "credit": _credit(mission2),
                     "office": _office_state(mission2), "events": _events(mission2)}
        return {"steps": steps, "replay": replay, "restarted_replay": restarted, "credit": final_credit, "office": first_office,
                "events": first_events, "next_mission": following}
    finally:
        parent.close()
        db.close()


def _receipts(report):
    from plugins.mission_control.artifacts import ArtifactStore
    from plugins.mission_control.worker_performance import WorkerPerformance
    from plugins.mission_control.specialist_bindings import bound_execution
    artifacts, grades, comparisons = ArtifactStore.open_default(), [], []
    for event in [*report["events"], *report["next_mission"]["events"]]:
        if event["kind"] not in {"worker.outcome.graded", "worker.comparison.verified"}:
            continue
        identity = event["payload"]["result_artifact_id"]
        result = json.loads(artifacts.read_bytes(event["mission_id"], identity))
        row = {"event": event, "artifact_id": identity, "result": result}
        if event["kind"] == "worker.outcome.graded":
            row["evidence"] = [json.loads(artifacts.read_bytes(event["mission_id"], item)) for item in result["evidence_artifact_ids"]]
            grades.append(row)
        else:
            comparisons.append(row)
    decisions = []
    for hook in report["execution_hooks"]:
        if hook["phase"] == "stop":
            execution = hook["execution"]
            bound, _ = bound_execution(execution["observation_context"]["binding_token"], execution["identity"])
            decisions.append({"identity": execution["identity"], "joint_decision": bound["joint_decision"],
                              "exploration": bound.get("exploration")})
    return {"grades": grades, "comparisons": comparisons, "decisions": decisions,
            "performance": WorkerPerformance.open_default().summaries(CATEGORY)}


def _execute(home, url, models, http, records, report):
    from nara_cli import lifecycle
    from plugins.mission_control.learning_runner import ProcessEvaluator
    original, evaluate = lifecycle.invoke_hook, ProcessEvaluator.__call__
    captured, evaluations = [], []
    report.update(execution_hooks=captured, evaluator_calls=evaluations)

    def observe(name, *args, **kwargs):
        if name == "subagent_execution":
            captured.append(copy.deepcopy(kwargs))
        return original(name, *args, **kwargs)

    def observe_grade(self, candidate, case):
        evaluations.append(copy.deepcopy(case))
        return evaluate(self, candidate, case)

    with patch.object(lifecycle, "invoke_hook", side_effect=observe), patch.object(ProcessEvaluator, "__call__", observe_grade):
        result = _run_steps(home, url, models, http, records, evaluations)
    return {**result, "execution_hooks": captured, "evaluator_calls": evaluations}


def run(output, scenario, image, docker_host):
    output.mkdir(parents=True, exist_ok=False)
    home = output / "profile"
    home.mkdir()
    os.environ.update(NARA_HOME=str(home), HOME=str(home), NARA_SINGLE_QUERY_SESSION="1")
    models = ControlledModels(scenario, home)
    report = {"scenario": scenario, "controlled_http": True, "metadata_simulated": True, "real_llm_calls": 0,
              "learning_gain_measured": False, "runtime_commit": subprocess.check_output(
                  ["git", "rev-parse", "HEAD"], text=True, timeout=15).strip(),
              "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "image": image, "docker_host": docker_host}
    rows = []
    try:
        with model_server(models.reply, [*MODELS, "exploration-leader"],
                          [MODELS[1]] if scenario == "probe_failure" else []) as (url, http):
            report.update(http=http, observations=models.observations, issued_tasks=models.calls_issued)
            _configure(home, url, image, docker_host, scenario)
            records = _memories(home)
            report.update(_execute(home, url, models, http, records, report))
            report.update(_receipts(report), records=records, http=http, observations=models.observations,
                          issued_tasks=models.calls_issued)
        rows = [row for step in report["steps"] for row in step["joined"].get("results", [])]
        rows.extend(report["next_mission"]["joined"].get("results", []))
        from evals.scoped_memory_workers.routed import _remaining
        report["remaining_containers"] = _remaining(docker_host, rows)
        from evals.automatic_exploration.checks import check
        report["checks"] = check(report)
        report["fixture_passed"] = all(report["checks"].values())
    except Exception as exc:
        logging.exception("Controlled automatic exploration proof failed")
        report.update(error=f"{type(exc).__name__}: {exc}", observations=models.observations, fixture_passed=False)
    _write(output / "result.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scenario", choices=("success", "failure", "probe_failure", "incompatible"), required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--docker-host", required=True)
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        result = run(args.output.resolve(), args.scenario, args.image, args.docker_host)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["fixture_passed"] else 1)
