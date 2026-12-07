"""Evaluate an inactive file-repair candidate through Nara's native skill loader."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from plugins.mission_control.learning import ProcedureCandidate
from plugins.mission_control.learning_deployment import skill_artifact


def main() -> None:
    request = json.load(sys.stdin)
    case = request["case"]
    candidate = request["candidate"]
    home = Path(os.environ["NARA_HOME"]).resolve()
    workdir = Path.cwd().resolve()
    expected = case["expected_content"].encode("utf-8")
    if hashlib.sha256(expected).hexdigest() != case["expected_sha256"]:
        raise ValueError("case expected content does not match its frozen digest")
    if case.get("model_digest"):
        with urllib.request.urlopen(
            case["endpoint"].removesuffix("/v1") + "/api/tags", timeout=10,
        ) as response:
            models = json.load(response)["models"]
        model = next((row for row in models if row.get("name") == case["model"]), None)
        if model is None or model.get("digest") != case["model_digest"]:
            raise ValueError("the frozen model digest is unavailable or changed")

    (home / "config.yaml").write_text(
        "model:\n"
        "  provider: custom\n"
        f"  base_url: {case['endpoint']}\n"
        f"  default: {case['model']}\n"
        "  context_length: 64000\n"
        "agent:\n  api_max_retries: 1\n"
        f"  run_budget_seconds: {case['run_budget_seconds']}\n"
        "updates:\n  check: false\n",
        encoding="utf-8",
    )
    skill_name = None
    if candidate is not None:
        candidate["steps"] = tuple(candidate["steps"])
        candidate["evidence_artifact_ids"] = tuple(candidate["evidence_artifact_ids"])
        skill_path, skill_bytes = skill_artifact(
            SimpleNamespace(skill_root=home / "skills"), ProcedureCandidate(**candidate))
        skill_path.mkdir(parents=True)
        (skill_path / "SKILL.md").write_bytes(skill_bytes)
        skill_name = skill_path.name

    query = workdir / "query.txt"
    query.write_text(case["prompt"], encoding="utf-8")
    command = [
        sys.executable, "-m", "nara_cli.main", "chat", "--query-file", str(query),
        "--in", str(workdir), "--provider", "custom", "--base-url", case["endpoint"],
        "--api-key", "local-ollama", "-m", case["model"],
        "-t", "file,terminal", "--max-turns", str(case["max_turns"]),
        "--format", "stream-json", "-Q",
    ]
    if skill_name:
        command.extend(["--skills", skill_name])
    deadline = json.loads((workdir / "evaluation-context.json").read_text())[
        "deadline_monotonic"]
    timeout = max(1.0, min(case["process_timeout_seconds"], deadline - time.monotonic() - 3))
    try:
        run = subprocess.run(command, env=os.environ.copy(), cwd=workdir,
                             capture_output=True, timeout=timeout, check=False)
        returncode, stdout, stderr = run.returncode, run.stdout, run.stderr
    except subprocess.TimeoutExpired as exc:
        returncode, stdout, stderr = None, exc.stdout or b"", exc.stderr or b""
    (workdir / "stdout.txt").write_bytes(stdout)
    (workdir / "stderr.txt").write_bytes(stderr)
    events = []
    for line in stdout.splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    terminal = next((event for event in reversed(events)
                     if event.get("type") == "result"), None)
    artifact = workdir / case["output_file"]
    observed = artifact.read_bytes() if artifact.is_file() else None
    unscored_reason = "timeout" if returncode is None else "missing_result" if terminal is None else None
    report = {
        "case_id": case["case_id"], "candidate_id": candidate["candidate_id"] if candidate else None,
        "native_skill": skill_name, "returncode": returncode,
        "terminal_exit_code": terminal.get("exit_code") if terminal else None,
        "terminal_error": terminal.get("error") if terminal else None,
        "tool_calls": sum(event.get("type") == "tool_use" for event in events),
        "output_sha256": hashlib.sha256(observed).hexdigest() if observed is not None else None,
        "output_size": len(observed) if observed is not None else None,
        "expected_sha256": case["expected_sha256"],
        "status": "unscored" if unscored_reason else "scored",
        "reason": unscored_reason,
        "score": None if unscored_reason else int(
            returncode == 0 and terminal.get("exit_code") == 0 and observed == expected),
    }
    (workdir / "result.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if unscored_reason:
        (workdir / "evaluation-diagnostics.json").write_text(
            json.dumps({"artifact_paths": ["stdout.txt", "stderr.txt", "result.json"]}),
            encoding="utf-8")
        raise ValueError(f"unscored native evaluation: {unscored_reason}")
    paths = ["query.txt", "stdout.txt", "stderr.txt", "result.json"]
    if observed is not None:
        paths.append(case["output_file"])
    print(json.dumps({"score": report["score"], "artifact_paths": paths}))


if __name__ == "__main__":
    main()
