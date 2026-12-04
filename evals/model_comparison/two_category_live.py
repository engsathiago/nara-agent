"""Freeze and run two local Ollama categories, then probe the measured child route."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import urlopen

from evals.generated_curriculum.run_zip_study import cli, write_json
from evals.model_comparison.run_local import execute, protocol as zip_protocol, write_profile


def order_protocol(models):
    cases = [
        [{"id": "A-1", "status": "approved", "quantity": 2, "unit_cents": 125},
         {"id": "B-2", "status": "pending", "quantity": 4, "unit_cents": 500}],
        [{"id": "P-7", "status": "approved", "quantity": 3, "unit_cents": 99},
         {"id": "P-8", "status": "rejected", "quantity": 1, "unit_cents": 12},
         {"id": "P-9", "status": "approved", "quantity": 2, "unit_cents": 250}],
        [{"id": "X-1", "status": "pending", "quantity": 5, "unit_cents": 47}],
    ]
    return {
        "category": "structured.approved-order-total",
        "instructions": "From the supplied lines, include only status approved. Keep their IDs in input order. "
                        "Return the sum of quantity times unit_cents as an integer. Return only schema JSON.",
        "json_schema": {"type": "object", "properties": {
            "approved_ids": {"type": "array", "items": {"type": "string"}},
            "total_cents": {"type": "integer"}},
            "required": ["approved_ids", "total_cents"], "additionalProperties": False},
        "routes": [{"provider": "custom", "model": model} for model in models],
        "cases": [{"case_id": f"order-{index}", "input": {"lines": lines},
                   "oracle": {"lines": lines}} for index, lines in enumerate(cases)],
        "evaluator": str(Path(__file__).with_name("order_total_grader.py").resolve()),
        "minimum_score": 1, "max_tokens": 768, "timeout": 120, "max_seconds": 600,
    }


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_worker_routes(categories, worker):
    """Check each child against quality, then cost and latency tie-breaks."""
    results = worker.get("results")
    if not isinstance(results, list) or len(results) != 2 * len(categories):
        raise ValueError("worker probe did not return two runs per category")
    for category in categories:
        rows = category["performance"]
        if (len(rows) != 2 or {row["benchmark_scope"] for row in rows} != {rows[0]["benchmark_scope"]}
                or any(row["graded_count"] != 3 or row["call_failure_count"]
                       or row["route_mismatch_count"] for row in rows)):
            raise ValueError(f"{category['category']} has incomplete or incomparable measurements")
        # This cohort configures equal reasoning/context capabilities, so these are
        # the operative dimensions of ModelCapabilityRegistry._model_rank.
        def rank(row):
            cost, duration = row["mean_cost_usd"], row["mean_duration_ms"]
            return (row["success_rate"], row["mean_score"],
                    -cost if cost is not None else float("-inf"),
                    -duration if duration is not None else float("-inf"))
        highest = max(map(rank, rows))
        winners = [row["model"] for row in rows if rank(row) == highest]
        if len(winners) != 1:
            raise ValueError(f"{category['category']} has no unique measured route")
        actual = [row for row in results if row.get("category") == category["category"]]
        if len(actual) != 2 or {row.get("repeat") for row in actual} != {0, 1}:
            raise ValueError(f"{category['category']} has incomplete worker replay")
        for row in actual:
            route = row.get("route") or {}
            if (row.get("status") != "completed" or (row.get("api_calls") or 0) < 1
                    or route.get("backend") != "nara-measured" or route.get("model") != winners[0]
                    or rows[0]["benchmark_scope"] not in route.get("label", "")):
                raise ValueError(f"{category['category']} did not execute the measured child route")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434",
                        help="Ollama API root for an isolated local benchmark server")
    args = parser.parse_args()
    if len(args.model) != 2 or len(set(args.model)) != 2:
        parser.error("supply exactly two distinct installed models")
    root = args.output.resolve()
    if root.exists():
        parser.error("--output must not exist")
    root.mkdir(parents=True)
    repo = Path(__file__).resolve().parents[2]
    ollama_url = args.ollama_url.rstrip("/")
    parsed_url = urlsplit(ollama_url)
    if (parsed_url.scheme != "http" or parsed_url.hostname not in {"127.0.0.1", "localhost"}
            or parsed_url.port is None or parsed_url.username or parsed_url.password
            or parsed_url.path or parsed_url.query or parsed_url.fragment):
        parser.error("--ollama-url must name a loopback Ollama server")
    with urlopen(f"{ollama_url}/api/tags", timeout=10) as response:
        installed = {row["name"]: row for row in json.load(response)["models"]}
    inventory = [{"model": name, "digest": installed[name]["digest"]} for name in args.model]
    write_profile(root, args.model, inventory, 768, base_url=f"{ollama_url}/v1")
    config_path = root / "config.yaml"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["plugins"]["enabled"] = ["mission_control"]
    config["delegation"] = {"backend": "nara-measured", "max_iterations": 2,
                            "max_concurrent_children": 1,
                            "backends": {"nara-measured": {"routes": [{
                                "provider": "custom", "model": model,
                                "base_url": f"{ollama_url}/v1", "api_key": "local-eval",
                                "worker_profile": {"version": 1, "toolsets": ["file"], "max_iterations": 2},
                                "capabilities": {"supports_tools": True, "supports_vision": False,
                                                 "supports_reasoning": False, "context_window": 32768},
                            } for model in args.model]}}}
    write_json(config_path, config)
    env = {key: value for key, value in os.environ.items()
           if key in {"PATH", "PYTHONPATH", "SYSTEMROOT", "WINDIR", "TZ", "LANG"}}
    env["NARA_HOME"] = str(root)
    protocols = (zip_protocol(args.model), order_protocol(args.model))
    frozen = {"models": inventory, "ollama_url": ollama_url, "git_head": subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=repo, text=True, timeout=10).strip(), "categories": []}
    for protocol in protocols:
        label = protocol["category"].replace(".", "-")
        case_dir = root / label
        case_dir.mkdir()
        spec_path = case_dir / "protocol.json"
        write_json(spec_path, protocol)
        job = cli(repo, case_dir, env, "enqueue", "model-benchmark-enqueue", "--protocol-file", str(spec_path))
        code = execute(repo, case_dir, env, job["mission_id"], protocol["max_seconds"])
        performance = cli(repo, case_dir, env, "performance", "model-performance", protocol["category"])
        frozen["categories"].append({"category": protocol["category"], "mission_id": job["mission_id"],
                                     "protocol_sha256": _sha256(spec_path), "exit_code": code,
                                     "performance": performance,
                                     "run_stdout_sha256": _sha256(case_dir / "run.stdout")})
        if code:
            write_json(root / "summary.json", frozen)
            raise SystemExit(f"benchmark {protocol['category']} failed; inspect {case_dir}")
    probe = subprocess.run([sys.executable, "-m", "evals.model_comparison.worker_probe",
                            "--profile", str(root)], cwd=repo, env=env,
                           capture_output=True, text=True, timeout=240, check=False)
    (root / "worker.stdout").write_text(probe.stdout, encoding="utf-8")
    (root / "worker.stderr").write_text(probe.stderr, encoding="utf-8")
    frozen["worker_exit_code"] = probe.returncode
    frozen["worker_stdout_sha256"] = _sha256(root / "worker.stdout")
    if probe.returncode == 0:
        frozen["worker"] = json.loads(probe.stdout)
        try:
            verify_worker_routes(frozen["categories"], frozen["worker"])
        except ValueError as exc:
            frozen["route_gate_error"] = str(exc)
    write_json(root / "summary.json", frozen)
    print(json.dumps(frozen, indent=2, ensure_ascii=False))
    if probe.returncode or frozen.get("route_gate_error"):
        raise SystemExit(f"worker route probe failed; inspect {root}")


if __name__ == "__main__":
    main()
