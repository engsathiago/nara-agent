"""Crash-injection worker for a bounded REA process capture of an owned fixture."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


CRASH_AFTER_EVIDENCE = 87
CRASH_WITHOUT_EVIDENCE = 88


def _final_json(stdout: str) -> dict[str, Any] | None:
    for line in reversed(stdout.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and "rea_progress" not in value:
            return value
    return None


def _capture(command: list[str], workdir: Path) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["REA_DARWIN_MODULE_CACHE_PATH"] = str(workdir.parent / "rea-module-cache")
    process = subprocess.Popen(  # health: allow HX006 -- bounded communicate terminates and reaps REA
        command, cwd=workdir, env=environment,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=45)
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        raise TimeoutError("REA capture exceeded 45 seconds") from None
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def run_worker(mode: str, workdir: Path, rea_cli: Path) -> int:
    attempts = workdir / "capture-attempts.txt"
    count = int(attempts.read_text(encoding="utf-8")) if attempts.exists() else 0
    attempts.write_text(str(count + 1), encoding="utf-8")
    try:
        captured = _capture(
            [str(rea_cli), "capture-process", str(workdir / "scenario.json"), "--format", "json"],
            workdir,
        )
        evidence = _final_json(captured.stdout)
        if captured.returncode != 0 or evidence is None or evidence.get("predicate_type") != "rea.process-capture":
            raise RuntimeError(f"REA capture failed with exit {captured.returncode}")
    except (OSError, RuntimeError, TimeoutError) as exc:
        (workdir / "worker-error.json").write_text(
            json.dumps({"error": str(exc)}, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return 3
    if mode == "known":
        temporary = workdir / "capture-evidence.tmp"
        temporary.write_text(json.dumps(evidence, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(workdir / "capture-evidence.json")
        os._exit(CRASH_AFTER_EVIDENCE)
    os._exit(CRASH_WITHOUT_EVIDENCE)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("known", "unknown"), required=True)
    parser.add_argument("--workdir", type=Path, required=True)
    parser.add_argument("--rea-cli", type=Path, required=True)
    args = parser.parse_args()
    return run_worker(args.mode, args.workdir, args.rea_cli)


if __name__ == "__main__":
    sys.exit(main())
