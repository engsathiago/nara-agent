"""Two synthetic missions exercise joint specialist/model/profile allocation.

Mission one researches a local source, implements, then explicitly explores an
alternative implementation. Mission two tests allocation from verified outcomes.
HTTP decisions are controlled; tools, child loops, grading, ledger and Office are real.
"""

import argparse
from contextlib import redirect_stdout
import copy
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from unittest.mock import patch

from evals.worker_reputation.run import _model_server, _write


MODELS = ["joint-reasoning-32k", "joint-engineering-64k", "joint-reader-16k"]
SPECIALISTS = ["dashboard_builder", "automation_builder", "source_reader"]
TEMPLATES = ["SYNTHETIC-JOINT-DASHBOARD-BUILDER", "SYNTHETIC-JOINT-AUTOMATION-BUILDER", "SYNTHETIC-JOINT-SOURCE-READER"]
PROFILES = [["terminal"], ["terminal", "file"], ["file"]]
EXPECTED_TOOLS = [{"terminal", "process_manage"},
                  {"terminal", "process_manage", "read_file", "write_file", "patch", "search_files"},
                  {"read_file", "write_file", "patch", "search_files"}]
IMPLEMENT = "planilha dashboard métricas implementação"
EXPLORE = "engenharia automação implementação métricas"
RESEARCH = "pesquisa fontes leitura métricas dashboard"
SOURCE = "Sum integer inputs; print one plain integer."
PRIVATE_ORACLE = "SYNTHETIC-JOINT-PRIVATE-ORACLE-682"


def _configure(home, url):
    catalog = home / "legiao" / "data"
    catalog.mkdir(parents=True)
    titles = ["Planilha Dashboard", "Engenharia Automação", "Pesquisa Fontes"]
    goals = [IMPLEMENT, EXPLORE, RESEARCH]
    summaries = [IMPLEMENT, "Implementação de métricas para dashboard", RESEARCH]
    agents = [{"id": identity, "nome": titles[i], "categoria": "métricas", "pedido": goals[i],
               "resumo": summaries[i], "orquestrador": False, "encadeia": []}
              for i, identity in enumerate(SPECIALISTS)]
    commands = [{"name": identity, "description": summaries[i],
                 "instructions": TEMPLATES[i] + ". Execute the synthetic task using your permitted tools."}
                for i, identity in enumerate(SPECIALISTS)]
    _write(catalog / "agents.json", {"schemaVersion": 1, "agents": agents})
    _write(catalog / "commands.json", {"schemaVersion": 1, "commands": commands})
    profiles = {"legiao:" + identity: {"version": 1, "toolsets": PROFILES[i], "max_iterations": 4}
                for i, identity in enumerate(SPECIALISTS)}
    routes = [{"provider": "custom", "model": model, "base_url": url,
               "worker_profile": {"version": 1, "toolsets": ["terminal", "file"], "max_iterations": 4},
               "capabilities": {"supports_tools": True, "supports_reasoning": i == 0,
                                "supports_vision": i == 2, "context_window": [32000, 64000, 16000][i]}}
              for i, model in enumerate(MODELS)]
    oracle = home / "private-oracle.json"
    _write(oracle, {"private_marker": PRIVATE_ORACLE, "research_expected": SOURCE})
    evaluator = Path(__file__).with_name("evaluator.py").resolve()
    rubric = {"version": 1, "evaluator_path": str(evaluator),
              "sha256": hashlib.sha256(evaluator.read_bytes()).hexdigest(), "criterion": "fixed-local-source-and-sum-code-v1",
              "pass_score": 1.0, "timeout_seconds": 10, "oracle_path": str(oracle)}
    config = {"updates": {"check": False}, "models_dev": {"url": "http://127.0.0.1:9/api.json"},
              "skills": {"creation_nudge_interval": 0}, "memory": {"nudge_interval": 0},
              "tools": {"tool_search": {"enabled": "off"}},
              "terminal": {"backend": "local", "cwd": str(home), "timeout": 15},
              "plugins": {"enabled": ["mission_control"], "entries": {"mission_control": {"settings": {
                  "legiao_path": str(catalog.parent), "specialist_worker_profiles": profiles}}}},
              "delegation": {"backend": "nara-measured", "max_iterations": 4, "max_concurrent_children": 1,
                             "oneshot_max_children": 3, "backends": {"nara-measured": {"routes": routes,
                                 "outcome_evaluators": {"synthetic_research": rubric, "synthetic_implementation": rubric}}}}}
    _write(home / "config.yaml", config)
    (home / "source.txt").write_text(SOURCE + "\n")


def _task(home, identity, goal, values, *, research=False, minimum=0, required=None):
    if (home / (identity + ".py")).exists():
        raise ValueError("Synthetic task output must not exist before its worker executes")
    payload = {"case_id": identity, "kind": "research" if research else "implementation", "values": values,
               "source_path": str(home / "source.txt"), "output_path": str(home / (identity + ".py"))}
    return {"goal": goal, "context": "CASE_JSON: " + json.dumps(payload) + " END_CASE_JSON",
            "task_category": "synthetic_research" if research else "synthetic_implementation",
            "min_context": minimum, "requires_vision": research,
            "required_tools": required if required is not None else ["read_file" if research else "terminal"]}


def _call(identity, name, arguments):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": identity, "type": "function",
             "function": {"name": name, "arguments": json.dumps(arguments)}}]}


class ControlledModels:
    def __init__(self):
        self.tasks, self.position, self.prefix = [], 0, ""
        self.observations, self.sent_tasks, self.unsupported_required_tools = [], [], []

    def begin(self, prefix, tasks):
        self.prefix, self.tasks, self.position = prefix, tasks, 0

    def reply(self, body):
        if body["model"] == "joint-leader":
            if self.position == len(self.tasks):
                return {"role": "assistant", "content": "CONTROLLED-MISSION-FINISHED"}
            task = copy.deepcopy(self.tasks[self.position])
            schema = next(row["function"] for row in body["tools"] if row["function"]["name"] == "delegate_task")
            properties = schema["parameters"]["properties"]["tasks"]["items"]["properties"]
            if "required_tools" not in properties:
                self.unsupported_required_tools.append(task["required_tools"])
                task.pop("required_tools")
            call_id = f"{self.prefix}-{self.position}"
            self.position += 1
            self.sent_tasks.append({"call_id": call_id, "task": task})
            return _call(call_id, "delegate_task", {"tasks": [task]})
        return self.worker(body)

    def worker(self, body):
        wire = json.dumps(body, ensure_ascii=False)
        indices = [i for i, marker in enumerate(TEMPLATES) if marker in wire]
        if len(indices) != 1:
            raise ValueError("Child did not receive exactly one specialist's instructions")
        index = indices[0]
        tools = {row["function"]["name"] for row in body["tools"]}
        if tools != EXPECTED_TOOLS[index]:
            raise ValueError("Actual child tools differ from its selected specialist profile")
        task = self.tasks[self.position - 1]
        payload = json.loads(re.search(r"CASE_JSON: (.+) END_CASE_JSON", task["context"]).group(1))
        results = [json.loads(row["content"]) for row in body["messages"] if row.get("role") == "tool"]
        if any(row.get("error") for row in results):
            raise ValueError("Synthetic tool execution failed")
        if payload["kind"] == "research":
            if not results:
                return _call("read-source", "read_file", {"path": payload["source_path"]})
            answer = "\n".join(line.partition("|")[2] for line in results[-1]["content"].splitlines()).strip()
        else:
            source = "import json,sys\nvalues=json.load(sys.stdin)\nprint(" + ("len" if index == 0 else "sum") + "(values))\n"
            if not results:
                if index == 1:
                    return _call("write-implementation", "write_file", {"path": payload["output_path"], "content": source})
                code = "from pathlib import Path; Path(" + repr(payload["output_path"]) + ").write_text(" + repr(source) + "); print('written')"
                return _call("write-implementation", "terminal", {"command": shlex.quote(sys.executable) + " -c " + shlex.quote(code)})
            if index == 1 and len(results) == 1:
                code = ("import subprocess,sys; r=subprocess.run([sys.executable," + repr(payload["output_path"]) +
                        "],input=" + repr(json.dumps(payload["values"])) + ",text=True,capture_output=True,timeout=3); print(r.stdout.strip()); sys.exit(r.returncode)")
                return _call("execute-implementation", "terminal", {"command": shlex.quote(sys.executable) + " -c " + shlex.quote(code)})
            answer = "artifact-written"
        self.observations.append({"case_id": payload["case_id"], "specialist": SPECIALISTS[index],
                                  "model": body["model"], "tools": sorted(tools), "tool_results": results,
                                  "instructions_delivered": TEMPLATES[index], "answer": answer})
        return {"role": "assistant", "content": answer}


def _mission(home, model_server, models, mission_id, tasks):
    from evals.scoped_memory_workers.routed_live import _office, _office_state
    from nara_state import SessionDB
    from plugins.mission_control.ledger import ExperienceLedger
    from run_agent import AIAgent
    session = mission_id + "-session"
    _office(session, mission_id)
    models.begin(mission_id, tasks)
    db = SessionDB(db_path=home / "state.db")
    db.ensure_session(session, source="cli")
    parent = AIAgent(provider="custom", base_url=model_server, api_key="no-key-required", model="joint-leader",
                     session_db=db, session_id=session, platform="cli", max_iterations=8,
                     enabled_toolsets=["terminal", "file", "delegation"], quiet_mode=True, skip_background_review=True)
    try:
        conversation = parent.run_conversation("Research the local requirement, implement it, and verify the alternative when requested.")
        joined = [{"call_id": row["tool_call_id"], "result": json.loads(row["content"])}
                  for row in conversation.get("messages", []) if row.get("role") == "tool"
                  and row.get("tool_call_id", "").startswith(mission_id)]
        return {"mission_id": mission_id, "session_id": session, "joined": joined,
                "office": _office_state(mission_id), "events": ExperienceLedger.open_default().events(mission_id)}
    finally:
        parent.close()
        db.close()


def _binding_records(stops):
    from plugins.mission_control.specialist_bindings import bound_execution
    result = []
    for event in stops:
        execution = event["execution"]
        bound, task = bound_execution(execution["observation_context"]["binding_token"], execution["identity"])
        result.append({"identity": execution["identity"], "goal": task["goal"],
                       "selected": bound.get("selected"), "joint_decision": bound.get("joint_decision"),
                       "operator_profile": bound.get("operator_profile"),
                       "instructions": bound.get("instructions"),
                       "model_recommendation": bound.get("model_recommendation")})
    return result


def _proofs(missions):
    from plugins.mission_control.artifacts import ArtifactStore
    store, proofs = ArtifactStore.open_default(), []
    for mission in missions:
        for event in mission["events"]:
            if event["kind"] != "worker.outcome.graded":
                continue
            result = json.loads(store.read_bytes(mission["mission_id"], event["payload"]["result_artifact_id"]))
            evidence = [json.loads(store.read_bytes(mission["mission_id"], identity))
                        for identity in result["evidence_artifact_ids"] if
                        store.read_bytes(mission["mission_id"], identity).startswith(b"{")]
            proofs.append({"mission_id": mission["mission_id"], "result": result, "evidence": evidence,
                           "result_artifact_id": event["payload"]["result_artifact_id"]})
    return proofs


def _sequence(home, url, models, calls):
    from nara_cli import lifecycle
    from plugins.mission_control.learning_runner import ProcessEvaluator
    from plugins.mission_control.ledger import ExperienceLedger
    captured, evaluator_calls = [], []
    original, evaluate = lifecycle.invoke_hook, ProcessEvaluator.__call__

    def observe(name, *args, **kwargs):
        if name == "subagent_execution" and kwargs.get("phase") == "stop":
            captured.append(copy.deepcopy(kwargs))
        return original(name, *args, **kwargs)

    def observe_evaluation(self, candidate, case):
        evaluator_calls.append(copy.deepcopy(case))
        return evaluate(self, candidate, case)

    with patch.object(lifecycle, "invoke_hook", side_effect=observe), patch.object(ProcessEvaluator, "__call__", observe_evaluation):
        first = _mission(home, url, models, "joint-mission-1", [
            _task(home, "research-1", RESEARCH, [], research=True),
            _task(home, "implementation-1", IMPLEMENT, [4, 7, 6]),
            _task(home, "alternative-1", EXPLORE, [6, 10, 5], minimum=64000)])
        second = _mission(home, url, models, "joint-mission-2", [
            _task(home, "implementation-2", IMPLEMENT, [9, 12, 4])])
        before = (len(calls), len(evaluator_calls), ExperienceLedger.open_default().events(second["mission_id"]))
        if captured:
            original("subagent_execution", **captured[-1])
        replay = {"kind": "observation replay only", "new_http": len(calls) - before[0],
                  "new_evaluator_calls": len(evaluator_calls) - before[1],
                  "events_unchanged": before[2] == ExperienceLedger.open_default().events(second["mission_id"])}
        negative_before = (len(models.observations), len(evaluator_calls))
        negative = _mission(home, url, models, "joint-negative", [
            _task(home, "unavailable", IMPLEMENT, [1, 2], required=["browser_navigate"])])
        unavailable = {"mission": negative, "new_workers": len(models.observations) - negative_before[0],
                       "new_evaluator_calls": len(evaluator_calls) - negative_before[1]}
    return {"missions": [first, second], "feedback_replay": replay, "unavailable": unavailable,
            "execution_hooks": captured, "bindings": _binding_records(captured),
            "proofs": _proofs([first, second]), "evaluator_calls": evaluator_calls,
            "http_requests": calls, "observations": models.observations,
            "sent_tasks": models.sent_tasks, "unsupported_required_tools": models.unsupported_required_tools}


def _passed(report):
    observed = report["observations"]
    expected = [(SPECIALISTS[2], MODELS[2]), (SPECIALISTS[0], MODELS[0]),
                (SPECIALISTS[1], MODELS[1]), (SPECIALISTS[1], MODELS[1])]
    pairs = [(row["specialist"], row["model"]) for row in observed]
    scores = {row["evidence"][0]["case_id"]: row["result"]["score"] for row in report["proofs"]}
    office_ok = all(len(mission["office"]["tasks"]) == len(mission["office"]["workers"]) == count
                    and all(task["status"] == "done" for task in mission["office"]["tasks"])
                    and all(worker["status"] == "released" for worker in mission["office"]["workers"])
                    and mission["office"]["status"] == "running" and not mission["office"]["verification_counts"]
                    for mission, count in zip(report["missions"], [3, 1]))
    return (pairs == expected and scores == {"research-1": 1.0, "implementation-1": 0.0,
                                            "alternative-1": 1.0, "implementation-2": 1.0}
            and office_ok and len(report["evaluator_calls"]) == 4 and report["oracle_not_forwarded"]
            and not report["unsupported_required_tools"] and report["feedback_replay"]["events_unchanged"]
            and report["feedback_replay"]["new_http"] == report["feedback_replay"]["new_evaluator_calls"] == 0
            and report["unavailable"]["new_workers"] == report["unavailable"]["new_evaluator_calls"] == 0
            and not report["unavailable"]["mission"]["office"]["tasks"])


def _artifact_checks(report):
    tasks = {}
    for item in report["sent_tasks"]:
        payload = json.loads(re.search(r"CASE_JSON: (.+) END_CASE_JSON", item["task"]["context"]).group(1))
        tasks[payload["case_id"]] = payload
    checks = []
    for proof in report["proofs"]:
        evidence = proof["evidence"][0]
        if evidence["kind"] != "implementation":
            continue
        task = tasks[evidence["case_id"]]
        digest = hashlib.sha256(Path(task["output_path"]).read_bytes()).hexdigest()
        emitted = [call for request in report["http_requests"] for message in request.get("messages", [])
                   for call in message.get("tool_calls", []) if call["function"]["name"] in {"terminal", "write_file"}
                   and task["output_path"] in call["function"]["arguments"]]
        checks.append({"case_id": evidence["case_id"], "output_path": task["output_path"],
                       "was_absent_before_worker": True, "observed_write_call": bool(emitted),
                       "sha256": digest, "matches_evaluated_artifact": digest == evidence["delivered_sha256"]})
    return checks


def _decision_checks(report):
    from plugins.mission_control.specialist_bindings import canonical, digest
    records = [row for row in report["bindings"] if row["identity"]["parent_session_id"] == "joint-mission-2-session"]
    if len(records) != 1 or not records[0].get("joint_decision"):
        return {"available": False, "passed": False}
    bound = records[0]
    decision = bound["joint_decision"]
    chosen = decision["chosen"]
    proof = next(row for row in report["proofs"] if row["evidence"][0]["case_id"] == "implementation-2")
    prior = next(row for row in report["proofs"] if row["evidence"][0]["case_id"] == "alternative-1")
    reference = {"mission_id": prior["mission_id"], "result_artifact_id": prior["result_artifact_id"]}
    exclusions = [row for row in decision["excluded"] if row.get("specialist_id") == SPECIALISTS[2]]
    observed = next(row for row in report["observations"] if row["case_id"] == "implementation-2")
    messages = [message.get("content") for request in report["http_requests"]
                if request.get("model") == chosen["model"] and "implementation-2" in json.dumps(request)
                for message in request.get("messages", [])]
    checks = {
        "joint_history_basis": decision["basis"] == "verified_joint_outcomes",
        "selected_identity": (chosen["source"], chosen["specialist_id"], chosen["provider"], chosen["model"]) ==
                             ("legiao", SPECIALISTS[1], "custom", MODELS[1]),
        "instruction_hash_matches": chosen["prompt_hash"] == bound["selected"]["prompt_hash"],
        "instructions_delivered_in_full": any(isinstance(message, str) and bound["instructions"] in message for message in messages),
        "configuration_matches_grade": chosen["configuration_key"] == proof["result"]["configuration_key"],
        "profile_hash_matches": chosen["profile_hash"] == digest(canonical(bound["operator_profile"])),
        "tools_match_real_schema": chosen["effective_tools"] == observed["tools"],
        "reason_persisted": bool(decision.get("reason")),
        "prior_grade_reference": reference in (chosen.get("performance") or {}).get("evidence_results", []),
        "incompatible_specialist_excluded": len(exclusions) == len(MODELS) and
            all(row["reason"] == "required_tools_unavailable" for row in exclusions) and
            not any(row.get("specialist_id") == SPECIALISTS[2] for row in decision["candidates"]),
    }
    return {"available": True, "passed": all(checks.values()), "checks": checks,
            "chosen": chosen, "excluded_file_only": exclusions}


def run(output):
    output.mkdir(parents=True, exist_ok=False)
    home = output / "profile"
    home.mkdir()
    os.environ.update(NARA_HOME=str(home), HOME=str(home), NARA_SINGLE_QUERY_SESSION="1")
    models = ControlledModels()
    report = {"controlled_models": True, "real_llm_calls": 0, "learning_gain_measured": False,
              "autonomous_exploration_claimed": False, "research_scope": "local synthetic source only",
              "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "evaluator_sha256": hashlib.sha256(Path(__file__).with_name("evaluator.py").read_bytes()).hexdigest(),
              "runtime_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, timeout=15).strip()}
    try:
        with _model_server(models.reply) as (url, calls):
            _configure(home, url)
            report.update(_sequence(home, url, models, calls))
        children = [row for row in calls if row.get("model") in MODELS]
        report["oracle_not_forwarded"] = bool(children) and PRIVATE_ORACLE not in json.dumps(children)
        report["artifact_checks"] = _artifact_checks(report)
        report["decision_checks"] = _decision_checks(report)
        report["fixture_passed"] = bool(_passed(report) and len(report["artifact_checks"]) == 3
                                        and all(row["observed_write_call"] and row["matches_evaluated_artifact"]
                                                for row in report["artifact_checks"]) and report["decision_checks"]["passed"])
    except Exception as exc:
        logging.exception("Controlled joint allocation proof failed")
        report.update(error=f"{type(exc).__name__}: {exc}", observations=models.observations, fixture_passed=False)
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
