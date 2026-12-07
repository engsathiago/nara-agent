"""Run a frozen, small real-agent transfer probe without touching the owner profile."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PLAN = Path(__file__).with_name("holdout_v1.json")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--nara-home", type=Path, required=True)
    parser.add_argument("--plan", type=Path, default=PLAN)
    args = parser.parse_args()
    output = args.output.resolve()
    home = args.nara_home.resolve()
    if not home.is_dir() or not (home / "config.yaml").is_file():
        raise SystemExit("pass an existing disposable NARA_HOME with its model config")
    if output.exists() and any(output.iterdir()):
        raise SystemExit("output directory must be new or empty")
    output.mkdir(parents=True, exist_ok=True)
    plan_bytes = args.plan.read_bytes()
    plan = json.loads(plan_bytes)
    if sorted(plan["order"]) != ["baseline", "candidate"]:
        raise SystemExit("plan order must contain baseline and candidate exactly once")
    if plan.get("model_digest"):
        tags_url = plan["endpoint"].removesuffix("/v1") + "/api/tags"
        with urllib.request.urlopen(tags_url, timeout=10) as response:
            models = json.load(response)["models"]
        model = next((row for row in models if row.get("name") == plan["model"]), None)
        if model is None or model.get("digest") != plan["model_digest"]:
            raise SystemExit("the frozen model digest is unavailable or changed")
    expected = plan["expected_content"].encode("utf-8")
    if _sha256(expected) != plan["expected_sha256"]:
        raise SystemExit("frozen expected bytes do not match the plan")
    env = {**os.environ, "NARA_HOME": str(home)}
    rows = []
    for variant in plan["order"]:
        workdir = output / variant
        workdir.mkdir()
        prompt = plan["prompt"]
        if variant == "candidate":
            prompt += "\n\nProcedimento aprendido:\n" + "\n".join(plan["candidate_steps"])
        query = workdir / "query.txt"
        query.write_text(prompt, encoding="utf-8")
        command = [
            sys.executable, "-m", "nara_cli.main", "chat",
            "--query-file", str(query), "--in", str(workdir),
            "--provider", "custom", "--base-url", plan["endpoint"],
            "--api-key", "local-ollama", "-m", plan["model"],
            "-t", plan["toolsets"], "--max-turns", str(plan["max_turns"]),
            "--run-budget", str(plan["run_budget_seconds"]),
            "--ignore-rules", "-Q",
        ]
        try:
            run = subprocess.run(command, cwd=ROOT, env=env, capture_output=True,
                                 timeout=plan["process_timeout_seconds"], check=False)
            returncode, stdout, stderr = run.returncode, run.stdout, run.stderr
        except subprocess.TimeoutExpired as exc:
            returncode, stdout, stderr = None, exc.stdout or b"", exc.stderr or b""
        (workdir / "stdout.txt").write_bytes(stdout)
        (workdir / "stderr.txt").write_bytes(stderr)
        artifact = workdir / plan["output_file"]
        observed = artifact.read_bytes() if artifact.is_file() else None
        reason = "timeout" if returncode is None else "process_exit" if returncode else None
        rows.append({
            "variant": variant, "returncode": returncode, "output_exists": observed is not None,
            "output_sha256": _sha256(observed) if observed is not None else None,
            "output_size": len(observed) if observed is not None else None,
            "status": "unscored" if reason else "scored", "reason": reason,
            "score": None if reason else int(observed == expected),
            "stdout_sha256": _sha256(stdout), "stderr_sha256": _sha256(stderr),
        })
    scores = {row["variant"]: row["score"] for row in rows}
    report = {
        "plan_sha256": _sha256(plan_bytes), "case_id": plan["case_id"],
        "model": plan["model"], "model_digest": plan.get("model_digest"),
        "expected_sha256": plan["expected_sha256"], "runs": rows,
        "delta": (scores["candidate"] - scores["baseline"]
                  if all(score is not None for score in scores.values()) else None),
    }
    (output / "result.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                                        encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
