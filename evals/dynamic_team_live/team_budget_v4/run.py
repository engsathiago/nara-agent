"""Run the preregistered paired panel through real Nara and a metered local Ollama."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import uuid

import nara_yaml as yaml

from evals.dynamic_team_live.run import _agent, _json, _specialist_tasks, _usage, installed_models, local_endpoint
from evals.dynamic_team_live.team_budget_v4.gateway import BudgetGateway, COMBINED_CAP, OUTPUT_CAP
from evals.dynamic_team_live.team_budget_v4.grade import grade


HERE = Path(__file__).resolve().parent
DEADLINE = 40
CLOUD_MODEL = "gemma4:31b"
CLOUD_ENDPOINT = "https://ollama.com"
PILOT_CASES = {
    "initial": ("delivery_clock", "meter_reconciliation"),
    "expanded": ("room_reassignment", "package_batches"),
}
CLOUD_WORKER_CAPS = {"initial": 384, "expanded": 1024}
MODEL = "qwen3.5:4b"
FROZEN = {
    "panel.json": "c5c4f3f8b9663c047fef2239388d4293108b0cbe3154feebef1ba72b8830c94a",
    "oracle.json": "bd93cb6ffe7864f3a4847a80bbb341554ac4b3ac3b9fb30325ee6f6eb63fe010",
    "grade.py": "5f5e925f6796e4255475fc4fed960fd196a513af613116f0e7a68a8c3c62c121",
}


def load_panel():
    for filename, digest in FROZEN.items():
        if hashlib.sha256((HERE / filename).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Frozen benchmark file changed: {filename}")
    return json.loads((HERE / "panel.json").read_text()), json.loads((HERE / "oracle.json").read_text())


def cloud_credentials(path):
    from dotenv import dotenv_values

    values = dotenv_values(path, interpolate=False)
    key = values.get("OLLAMA_API_KEY") or values.get("OLLAMA_CLOUD_API_KEY")
    if not key:
        raise ValueError("Missing Ollama Cloud credential")
    return key


def direct_or_team(case, args, leader, db, session_id, endpoint):
    from plugins.mission_control.specialists import SpecialistResolver
    from tools.delegate_tool import delegate_task

    prompt = (case["request"] + "\nResponda apenas um objeto JSON com números inteiros e exatamente "
              "estas chaves: " + ", ".join(case["fields"]) + ".")
    result = {"children": [], "specialist_decisions": []}
    if args.worker == "team":
        case = dict(case, category="business.operations")
        resolver = SpecialistResolver.open_default()
        if not resolver.legiao or not resolver.legiao.available():
            raise ValueError("Legiao catalog is unavailable")
        db.ensure_session(session_id, source="cli", model=MODEL)
        tasks, decisions = _specialist_tasks(case, resolver, session_id=session_id,
                                            delegation_config=delegation_config(endpoint))
        delegated = json.loads(delegate_task(tasks=tasks, parent_agent=leader, background=False))
        children = delegated.get("results") or []
        result.update(children=children, specialist_decisions=decisions, delegation_raw=delegated)
        if len(children) != 2 or any(row.get("status") != "completed"
                                    or row.get("route", {}).get("backend") != "nara-measured"
                                    for row in children):
            return dict(result, completed=False, final_response=None)
        prompt += "\n\nContribuições:\n" + "\n".join(
            f"Especialista {index}: {row.get('summary', '')}" for index, row in enumerate(children, 1)
        )
    answer = leader.run_conversation(prompt)
    return dict(result, completed=bool(answer.get("completed")), final_response=answer.get("final_response"))


def delegation_config(endpoint):
    return {
        "backend": "nara-measured", "max_iterations": 2, "max_concurrent_children": 2,
        "backends": {"nara-measured": {"routes": [{
            "provider": "custom", "model": MODEL, "base_url": endpoint + "/worker/v1", "api_key": "ollama",
            "capabilities": {"supports_tools": True, "supports_vision": False,
                             "supports_reasoning": False, "context_window": 8192},
        }]}}
    }


def execute_worker(case, args):
    home = args.output / "profile"
    home.mkdir()
    os.environ["NARA_HOME"] = str(home)
    os.environ["NARA_LEGIAO_HOME"] = str(args.legiao_root)
    from nara_cli.plugins import PluginManager
    from nara_state import SessionDB

    config = {"plugins": {"enabled": ["mission_control"]}, "delegation": delegation_config(args.endpoint),
              "model": {"streaming": False},
              "auxiliary": {"title_generation": {"model_upgrade_enabled": False}}}
    (home / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    manager = PluginManager()
    manager.discover_and_load()
    session_id = "budget-" + uuid.uuid4().hex
    db = SessionDB(db_path=home / "state.db")
    leader = _agent(db, session_id, MODEL, args.endpoint + "/leader",
                    max_output_tokens=OUTPUT_CAP, ollama_no_think=True)
    try:
        result = direct_or_team(case, args, leader, db, session_id, args.endpoint)
        db.flush_for_read()
        result["nara_usage"] = _usage(home / "state.db", session_id)
        _json(args.output / "result.json", result)
    finally:
        leader.close()
        db.close()
        manager.unload()


def run_arm(case, expected, role, args, gateway, stop):
    name = f"{case['id']}-{role}"
    folder = args.output / name
    folder.mkdir()
    command = [sys.executable, "-m", __spec__.name, "--live", "--endpoint", f"{gateway.endpoint}/{name}",
               "--legiao-root", str(args.legiao_root), "--output", str(folder),
               "--worker", role, "--case", case["id"]]
    if args.cloud_pilot:
        command.extend(["--cloud-pilot", "--cloud-cohort", args.cloud_cohort])
    started = time.monotonic()
    deadline = min(started + DEADLINE, stop)
    arm = gateway.activate(name, role == "team", deadline)
    with (folder / "stdout").open("w") as stdout, (folder / "stderr").open("w") as stderr:
        env = dict(os.environ, NARA_HOME=str(folder / "profile"), NARA_RUNTIME_DIR=str(folder / "runtime"))
        process = subprocess.Popen(command, stdout=stdout, stderr=stderr, start_new_session=True, env=env)
        try:
            process.wait(timeout=max(0, deadline - time.monotonic()))
            status = "returned" if process.returncode == 0 else "worker_error"
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            status = "timeout"
    elapsed = time.monotonic() - started
    result_file = folder / "result.json"
    result = json.loads(result_file.read_text()) if result_file.is_file() else {}
    with gateway.lock:
        calls = [dict(call) for call in arm["calls"]]
        metered = [call["usage"] for call in calls if call["status"] == "metered"]
        reported = [call["usage"] for call in calls if "usage" in call]
        input_tokens = sum(usage["prompt_tokens"] for usage in reported
                           if type(usage.get("prompt_tokens")) is int)
        output_tokens = sum(usage["completion_tokens"] for usage in reported
                            if type(usage.get("completion_tokens")) is int)
        budget_valid = (not arm["invalid"] and len(metered) == len(calls) == (3 if role == "team" else 1)
                        and output_tokens <= OUTPUT_CAP and input_tokens + output_tokens <= COMBINED_CAP)
    checks = grade(expected, result.get("final_response") if budget_valid and status == "returned"
                   and result.get("completed") else None)
    receipt = dict(result, status=status, elapsed_seconds=round(elapsed, 3), budget_valid=budget_valid,
                   input_tokens_observed=input_tokens, output_tokens_observed=output_tokens,
                   ollama_calls=calls, monetary_cost=None, checks=checks, score=sum(checks.values()))
    _json(folder / "receipt.json", receipt)
    return receipt


def operationally_valid(row):
    return (row["budget_valid"] and row.get("completed") and row["status"] == "returned"
            and all(call["finish_reason"] == "stop" for call in row["ollama_calls"]))


def run_panel(args, panel, oracle):
    stop = time.monotonic() + 580
    if args.cloud_pilot:
        if args.endpoint != CLOUD_ENDPOINT or args.cloud_credentials is None:
            raise ValueError("Cloud pilot requires the Ollama HTTPS endpoint and a credential file")
        cloud_key = cloud_credentials(args.cloud_credentials)
        panel = [case for case in panel if case["id"] in PILOT_CASES[args.cloud_cohort]]
        model_digest = {MODEL: None}
    else:
        cloud_key = None
        model_digest = installed_models(local_endpoint(args.endpoint), (MODEL,))
    args.output.mkdir(parents=True)
    report = {"model_digests": model_digest, "deadline_seconds": DEADLINE, "output_cap": OUTPUT_CAP,
              "combined_cap": COMBINED_CAP, "frozen": FROZEN, "cases": [],
              "model": MODEL, "upstream": args.endpoint,
              "cloud_cohort": args.cloud_cohort if args.cloud_pilot else None}
    worker_cap = CLOUD_WORKER_CAPS[args.cloud_cohort] if args.cloud_pilot else None
    starts_with_team = args.cloud_pilot and args.cloud_cohort == "expanded"
    with BudgetGateway(args.endpoint, MODEL, cloud_key=cloud_key, output_cap=OUTPUT_CAP,
                       combined_cap=COMBINED_CAP, worker_cap=worker_cap) as gateway:
        for index, case in enumerate(panel):
            roles = ("direct", "team") if index % 2 == starts_with_team else ("team", "direct")
            rows = {}
            for role in roles:
                if stop - time.monotonic() < DEADLINE:
                    raise TimeoutError("Global deadline can no longer accommodate a full arm")
                row = run_arm(case, oracle[case["id"]], role, args, gateway, stop)
                rows[role] = row
                if args.cloud_pilot and not operationally_valid(row):
                    break
            report["cases"].append({"id": case["id"], "order": roles, **rows})
            load_panel()
            _json(args.output / "report.json", report)
            if args.cloud_pilot and not operationally_valid(row):
                break


def main():
    global MODEL, DEADLINE, OUTPUT_CAP, COMBINED_CAP

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--legiao-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--worker", choices=["direct", "team"], help=argparse.SUPPRESS)
    parser.add_argument("--case", help=argparse.SUPPRESS)
    parser.add_argument("--cloud-pilot", action="store_true")
    parser.add_argument("--cloud-credentials", type=Path)
    parser.add_argument("--cloud-cohort", choices=PILOT_CASES, default="initial")
    args = parser.parse_args()
    if args.cloud_pilot:
        MODEL, DEADLINE, COMBINED_CAP = CLOUD_MODEL, 90, 16384
        OUTPUT_CAP = 3072 if args.cloud_cohort == "expanded" else 1536
    panel, oracle = load_panel()
    if args.worker:
        execute_worker(next(case for case in panel if case["id"] == args.case), args)
    else:
        run_panel(args, panel, oracle)


if __name__ == "__main__":
    main()
