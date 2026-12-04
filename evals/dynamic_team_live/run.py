"""Run a bounded, opt-in A/B benchmark through real AIAgent and delegate_task.

The harness uses a disposable NARA_HOME, the installed Legiao catalog and Ollama's
OpenAI-compatible local endpoint. It records failures as failures. No fixture
sleep, simulated worker or automatic phase promotion is involved.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener
import uuid

import nara_yaml as yaml

from evals.dynamic_team_live.cases import CASES
from evals.dynamic_team_live.receipts import STRUCTURED_V3_SHA256, export_receipt
from evals.dynamic_team_live import structured_v3


SUITES = {"legacy-v1": CASES, structured_v3.SUITE: structured_v3.CASES}


def frozen_suite_sha256(suite: str) -> str | None:
    if suite != structured_v3.SUITE:
        return None
    actual = hashlib.sha256(Path(structured_v3.__file__).read_bytes()).hexdigest()
    if actual != STRUCTURED_V3_SHA256:
        raise ValueError("Frozen structured-v3 source changed")
    return actual


def local_endpoint(value: str) -> str:
    parsed = urlsplit(value)
    if (parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
            or parsed.username or parsed.password or parsed.path not in {"", "/"}
            or parsed.query or parsed.fragment):
        raise ValueError("Ollama endpoint must be local HTTP without credentials")
    return value.rstrip("/")


def installed_models(endpoint: str, names: tuple[str, ...]) -> dict[str, str]:
    opener = build_opener(ProxyHandler({}))
    with opener.open(endpoint + "/api/tags", timeout=10) as response:
        payload = json.load(response)
    found = {row["name"]: row["digest"] for row in payload.get("models", [])
             if isinstance(row, dict) and isinstance(row.get("name"), str)
             and isinstance(row.get("digest"), str)}
    absent = sorted(set(names) - found.keys())
    if absent:
        raise ValueError("Ollama model missing: " + ", ".join(absent))
    return {name: found[name] for name in names}


def parse_answer(text: str) -> dict | None:
    text = str(text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1]) if lines[-1].strip() == "```" else text
    try:
        value = json.loads(text)
    except (ValueError, TypeError):
        return None
    return value if isinstance(value, dict) else None


def grade(case: dict, response: str) -> dict:
    if "expected_object" in case:
        return structured_v3.grade(case, response)
    answer = parse_answer(response)
    checks: dict[str, bool] = {}
    for key, expected in case["expected_numbers"].items():
        value = answer.get(key) if answer else None
        try:
            checks[key] = not isinstance(value, bool) and abs(float(value) - expected) <= 0.02
        except (TypeError, ValueError, OverflowError):
            checks[key] = False
    for key, alternatives in case["expected_words"].items():
        value = answer.get(key) if answer else None
        checks[key] = isinstance(value, str) and bool(value.strip()) and any(
            word in value.casefold() for word in alternatives)
    return {"score": sum(checks.values()) / len(checks), "checks": checks,
            "parseable": answer is not None}


def _json(path: Path, data: object) -> str:
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _usage(db_path: Path, root_session: str) -> dict:
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("""WITH RECURSIVE family(id) AS (
          SELECT id FROM sessions WHERE id = ?
          UNION ALL SELECT s.id FROM sessions s JOIN family f ON s.parent_session_id = f.id
        ) SELECT u.session_id, u.model, u.api_call_count, u.input_tokens, u.output_tokens,
          u.estimated_cost_usd, u.actual_cost_usd, u.cost_status
          FROM session_model_usage u JOIN family f ON f.id = u.session_id
          ORDER BY u.session_id, u.model""", (root_session,)).fetchall()
    details = [{"session_id": row[0], "model": row[1], "api_calls": row[2],
                "input_tokens": row[3], "output_tokens": row[4],
                "estimated_cost_usd": row[5], "actual_cost_usd": row[6],
                "cost_status": row[7]} for row in rows]
    return {"rows": details, "api_calls": sum(row["api_calls"] for row in details),
            "input_tokens": sum(row["input_tokens"] for row in details),
            "output_tokens": sum(row["output_tokens"] for row in details),
            "estimated_cost_usd": sum(row["estimated_cost_usd"] for row in details),
            "cost_observed": all(row["cost_status"] not in {None, "unknown"} for row in details)
            if details else False}


def _agent(db, session_id: str, model: str, endpoint: str, *,
           max_output_tokens: int | None = None, ollama_no_think: bool = False):
    from run_agent import AIAgent
    return AIAgent(provider="custom", base_url=endpoint + "/v1", api_key="ollama",
                   model=model, session_db=db, session_id=session_id, quiet_mode=True,
                   platform="cli", enabled_toolsets=["dynamic_team_benchmark_no_tools"],
                   max_iterations=3, skip_memory=True, skip_background_review=True,
                   max_tokens=max_output_tokens,
                   request_overrides={"extra_body": {"think": False}} if ollama_no_think else None,
                   cwd=str(Path(__file__).resolve().parents[2]))


def _prompt(case: dict) -> str:
    if "expected_object" in case:
        return structured_v3.prompt(case)
    keys = [*case["expected_numbers"], *case["expected_words"]]
    return (case["request"] + "\nResponda somente um objeto JSON válido com exatamente estas chaves: "
            + ", ".join(keys) + ". Valores numéricos devem ser números JSON, sem unidades.")


def _specialist_tasks(case: dict, resolver, *, session_id: str = "", delegation_config: dict | None = None) -> tuple[list[dict], list[dict]]:
    from plugins.mission_control.specialist_dispatch import _bind_task

    tasks, receipts = [], []
    for index, description in enumerate(case["tasks"]):
        task = {"goal": description + "\nResponda com contas ou justificativa; não execute ferramentas.",
                "context": "Solicitação original do usuário:\n" + case["request"],
                "task_category": case["category"]}
        binding = _bind_task(task, resolver, {}, delegation_config or {}, session_id, {}, None, None)
        receipts.append({"task_index": index, "decision_id": binding["decision_id"] if binding else None,
                         "specialist": binding["selected"] if binding else None,
                         "context_sha256": hashlib.sha256(task.get("context", "").encode()).hexdigest()})
        tasks.append(task)
    return tasks, receipts


def run_case(case: dict, folder: Path, *, model: str, worker_model: str,
             endpoint: str, legiao_root: Path, max_output_tokens: int | None = None,
             ollama_no_think: bool = False) -> dict:
    from nara_cli.plugins import PluginManager
    from nara_state import SessionDB
    from plugins.mission_control.specialists import SpecialistResolver
    from tools.delegate_tool import delegate_task

    folder.mkdir(parents=True)
    home = folder / "profile"
    home.mkdir()
    config = {"plugins": {"enabled": ["mission_control"]},
              "delegation": {"backend": "nara-measured", "max_iterations": 2,
                             "max_concurrent_children": 2,
                             "backends": {"nara-measured": {"routes": [{
                                 "provider": "custom", "model": worker_model,
                                 "base_url": endpoint + "/v1", "api_key": "ollama",
                                 **({"request_overrides": {"extra_body": {"think": False}}}
                                    if ollama_no_think else {}),
                                 "capabilities": {"supports_tools": True, "supports_vision": False,
                                                  "supports_reasoning": False, "context_window": 8192},
                             }]}}}}
    _json(home / "benchmark-config.json", config)
    (home / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    previous_home, previous_legiao = os.environ.get("NARA_HOME"), os.environ.get("NARA_LEGIAO_HOME")
    os.environ["NARA_HOME"] = str(home)
    os.environ["NARA_LEGIAO_HOME"] = str(legiao_root)
    manager = PluginManager()
    db = None
    try:
        manager.discover_and_load()
        resolver = SpecialistResolver.open_default()
        if not resolver.legiao or not resolver.legiao.available():
            raise ValueError("Legiao catalog is unavailable: " + str(legiao_root))
        direct_id, team_id = ("live-" + uuid.uuid4().hex for _ in range(2))
        db = SessionDB(db_path=home / "state.db")
        direct = _agent(db, direct_id, model, endpoint,
                        max_output_tokens=max_output_tokens, ollama_no_think=ollama_no_think)
        try:
            started = time.monotonic()
            direct_result = direct.run_conversation(_prompt(case))
            direct_seconds = time.monotonic() - started
        finally:
            direct.close()
        direct_receipt = {"completed": bool(direct_result.get("completed")),
                          "final_response": direct_result.get("final_response"),
                          "elapsed_seconds": round(direct_seconds, 3),
                          "grade": grade(case, direct_result.get("final_response")),
                          "session_id": direct_id}
        _json(folder / "direct.json", direct_receipt)

        tasks, decisions = _specialist_tasks(case, resolver, session_id=team_id,
                                            delegation_config=config["delegation"])
        db.ensure_session(team_id, source="cli", model=model)
        leader = _agent(db, team_id, model, endpoint,
                        max_output_tokens=max_output_tokens, ollama_no_think=ollama_no_think)
        try:
            started = time.monotonic()
            delegated = json.loads(delegate_task(tasks=tasks, parent_agent=leader, background=False))
            results = delegated.get("results") or []
            valid_children = (len(results) == len(tasks) and all(
                row.get("status") == "completed" and row.get("route", {}).get("backend") == "nara-measured"
                for row in results))
            team_result = None
            if valid_children:
                evidence = "\n".join(f"Especialista {i + 1}: {row.get('summary', '')}"
                                     for i, row in enumerate(results))
                team_result = leader.run_conversation(_prompt(case) + "\n\nContribuições:\n" + evidence)
            team_seconds = time.monotonic() - started
        finally:
            leader.close()
        team_receipt = {"children": results, "delegation_raw": delegated,
                        "specialist_decisions": decisions, "all_children_completed": valid_children,
                        "completed": bool(team_result and team_result.get("completed")),
                        "final_response": team_result.get("final_response") if team_result else None,
                        "elapsed_seconds": round(team_seconds, 3),
                        "grade": grade(case, team_result.get("final_response") if team_result else ""),
                        "session_id": team_id}
        _json(folder / "team.json", team_receipt)
        # Close the writers before reading the actual per-session ledger.
        db.flush_for_read()
        direct_receipt["usage"] = _usage(home / "state.db", direct_id)
        team_receipt["usage"] = _usage(home / "state.db", team_id)
        _json(folder / "direct.json", direct_receipt)
        _json(folder / "team.json", team_receipt)
        outcome = {"case_id": case["id"], "direct_score": direct_receipt["grade"]["score"],
                   "team_score": team_receipt["grade"]["score"],
                   "direct_seconds": direct_receipt["elapsed_seconds"],
                   "team_seconds": team_receipt["elapsed_seconds"],
                   "direct_tokens": sum(direct_receipt["usage"][key] for key in ("input_tokens", "output_tokens")),
                   "team_tokens": sum(team_receipt["usage"][key] for key in ("input_tokens", "output_tokens")),
                   "verified_team": bool(valid_children and team_receipt["completed"]),
                   "evidence_sha256": {name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
                                       for name in ("direct.json", "team.json")}}
        _json(folder / "outcome.json", outcome)
        return outcome
    finally:
        if db is not None:
            db.close()
        manager.unload()
        if previous_home is None:
            os.environ.pop("NARA_HOME", None)
        else:
            os.environ["NARA_HOME"] = previous_home
        if previous_legiao is None:
            os.environ.pop("NARA_LEGIAO_HOME", None)
        else:
            os.environ["NARA_LEGIAO_HOME"] = previous_legiao


def _run_bounded_case(case: dict, output: Path, command: list[str], timeout: int) -> dict:
    stdout_path = output / f"{case['id']}.stdout"
    stderr_path = output / f"{case['id']}.stderr"
    with stdout_path.open('w', encoding='utf-8') as stdout, stderr_path.open('w', encoding='utf-8') as stderr:
        child = subprocess.Popen(command, stdout=stdout, stderr=stderr, start_new_session=True)
        try:
            exit_code = child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait(timeout=5)
            return {'case_id': case['id'], 'verified_team': False,
                    'error_type': 'CaseTimeout', 'timeout_seconds': timeout}
    if exit_code:
        return {'case_id': case['id'], 'verified_team': False,
                'error_type': 'WorkerExit', 'exit_code': exit_code}
    try:
        row = json.loads((output / case['id'] / 'outcome.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'case_id': case['id'], 'verified_team': False,
                'error_type': 'MissingOutcome'}
    if not isinstance(row, dict) or row.get('case_id') != case['id']:
        return {'case_id': case['id'], 'verified_team': False,
                'error_type': 'InvalidOutcome'}
    return row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="required opt-in for real Ollama calls")
    parser.add_argument("--endpoint", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3.5:4b")
    parser.add_argument("--worker-model", default="llama3.2:3b")
    parser.add_argument("--max-output-tokens", type=int,
                        help="shared output cap for direct agent, leader and children (64-4096)")
    parser.add_argument("--ollama-no-think", action="store_true",
                        help="request think=false for every Ollama model call")
    parser.add_argument("--legiao-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt-dir", type=Path, help="archive compact evidence outside the raw run")
    parser.add_argument("--case-timeout", type=int, default=300,
                        help="outer deadline per case in seconds (120-900)")
    parser.add_argument("--suite", choices=tuple(SUITES), default="legacy-v1",
                        help="frozen case and grading suite; structured-v3 is a new trial")
    parser.add_argument("--worker-case", choices=[case['id'] for cases in SUITES.values() for case in cases],
                        help=argparse.SUPPRESS)
    parser.add_argument("--expected-suite-sha256", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not args.live:
        parser.error("--live is required; this benchmark calls real Ollama models")
    if not 120 <= args.case_timeout <= 900:
        parser.error("--case-timeout must be between 120 and 900 seconds")
    if args.max_output_tokens is not None and not 64 <= args.max_output_tokens <= 4096:
        parser.error("--max-output-tokens must be between 64 and 4096")
    suite_digest = frozen_suite_sha256(args.suite)
    if args.expected_suite_sha256 and args.expected_suite_sha256 != suite_digest:
        parser.error("worker suite digest differs from parent")
    endpoint = local_endpoint(args.endpoint)
    digests = installed_models(endpoint, (args.model, args.worker_model))
    cases = SUITES[args.suite]
    output = args.output.resolve()
    legiao_root = args.legiao_root.resolve()
    if args.worker_case:
        case = next((case for case in cases if case['id'] == args.worker_case), None)
        if case is None:
            parser.error("--worker-case does not belong to --suite")
        row = run_case(case, output / case['id'], model=args.model,
                       worker_model=args.worker_model, endpoint=endpoint,
                       legiao_root=legiao_root, max_output_tokens=args.max_output_tokens,
                       ollama_no_think=args.ollama_no_think)
        if frozen_suite_sha256(args.suite) != suite_digest:
            raise ValueError("Frozen benchmark changed during worker execution")
        print(json.dumps(row, ensure_ascii=False))
        return 0
    if output.exists():
        parser.error("--output must not already exist")
    output.mkdir(parents=True)
    rows = []
    for case in cases:
        command = [sys.executable, '-m', 'evals.dynamic_team_live.run', '--live',
                   '--endpoint', endpoint, '--model', args.model,
                   '--worker-model', args.worker_model, '--legiao-root', str(legiao_root),
                   '--output', str(output), '--suite', args.suite, '--worker-case', case['id'],
                   '--case-timeout', str(args.case_timeout)]
        if args.max_output_tokens is not None:
            command.extend(('--max-output-tokens', str(args.max_output_tokens)))
        if args.ollama_no_think:
            command.append('--ollama-no-think')
        if suite_digest:
            command.extend(('--expected-suite-sha256', suite_digest))
        rows.append(_run_bounded_case(case, output, command, args.case_timeout))
        if frozen_suite_sha256(args.suite) != suite_digest:
            raise ValueError("Frozen benchmark changed during paired execution")
    report = {"schema_version": 1, "kind": "dynamic_team_live",
              "suite": args.suite,
              "suite_source_sha256": suite_digest,
              "specialist_binding": "mission_control.specialist_dispatch._bind_task",
              "worker_input": "case_request_and_assigned_goal",
              "status": "completed_with_evidence"
              if all(row.get("verified_team") for row in rows) else "incomplete",
              "model": args.model, "worker_model": args.worker_model,
              "max_output_tokens": args.max_output_tokens,
              "ollama_no_think": args.ollama_no_think,
              "models": digests, "cases": rows, "case_timeout_seconds": args.case_timeout,
              "interpretation": "A comparison only; no automatic phase promotion or model selection."}
    _json(output / "report.json", report)
    if args.receipt_dir:
        print(export_receipt(output, args.receipt_dir), file=sys.stderr)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "completed_with_evidence" else 1


if __name__ == "__main__":
    raise SystemExit(main())
