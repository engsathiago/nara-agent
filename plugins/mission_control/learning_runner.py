"""Run independent transfer cases in separate processes and retain their evidence."""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Any

from plugins.mission_control.learning_failure import archive_failure


def load_evaluation_cases(path: Path, development_case_ids: set[str]) -> list[dict[str, Any]]:
    cases = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(cases, dict):
        cases = cases.get("cases")
    if not isinstance(cases, list) or any(
        not isinstance(case, dict) or not case.get("case_id") for case in cases
    ):
        raise ValueError("cases file must contain cases with unique case_id values")
    ids = [str(case["case_id"]) for case in cases]
    if len(ids) != len(set(ids)) or not development_case_ids <= set(ids):
        raise ValueError("case ids must be unique and development cases must exist")
    return cases


class ProcessEvaluator:
    def __init__(self, path: Path | str, evidence_root: Path | str, *, timeout: float = 30.0,
                 python_script: bool | None = None):
        self.path = Path(path).resolve()
        if not self.path.is_file():
            raise ValueError(f"evaluator file not found: {self.path}")
        if not 1 <= timeout <= 120:
            raise ValueError("evaluator timeout must be between 1 and 120 seconds")
        self.timeout = timeout
        self.python_script = self.path.suffix == ".py" if python_script is None else python_script
        self.evidence_root = Path(evidence_root)
        source = self.path.read_bytes()
        self.sha256 = hashlib.sha256(source).hexdigest()
        self.archived_path = self.evidence_root / self.sha256[:2] / self.sha256
        self.archived_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.archived_path.exists():
            with NamedTemporaryFile("wb", dir=self.archived_path.parent, delete=False) as output:
                output.write(source)
                staged = Path(output.name)
            staged.replace(self.archived_path)
            self.archived_path.chmod(self.path.stat().st_mode & 0o777)

    def __call__(self, candidate, case: dict[str, Any]) -> dict[str, Any]:
        if hashlib.sha256(self.archived_path.read_bytes()).hexdigest() != self.sha256:
            raise ValueError("evaluator source is missing or changed")
        with TemporaryDirectory(prefix="nara-transfer-case-") as temp:
            workdir = Path(temp).resolve()
            (workdir / "profile").mkdir()
            request = self.prepare_request(workdir, candidate, case)
            command = ([sys.executable, str(self.archived_path)] if self.python_script
                       else [str(self.archived_path)])
            allowed = {"PATH", "SYSTEMROOT", "WINDIR", "TZ", "LANG", "PYTHONPATH"}
            env = {key: value for key, value in os.environ.items() if key in allowed}
            # Only the exact, caller-pinned ZIP oracle bytes may receive the cloud
            # credential. Generic evaluators keep their scrubbed environment.
            # health: allow HX002 -- This eval-only hash gate is ephemeral; it carries no credential.
            cloud_oracle_hashes = set(filter(None, os.environ.get("NARA_EVAL_CLOUD_ORACLE_SHA256", "").split(",")))
            if self.sha256 in cloud_oracle_hashes:
                key = os.environ.get("OLLAMA_API_KEY")
                if not key:
                    raise ValueError("pinned cloud oracle credential unavailable")
                env["OLLAMA_API_KEY"] = key
            env["NARA_HOME"] = str(workdir / "profile")
            return self._run_process(command, request, env, workdir)

    def _run_process(self, command, request, env, workdir):
        result = None
        secrets = tuple(env[key] for key in ("OLLAMA_API_KEY",) if env.get(key))
        try:
            (workdir / "evaluation-context.json").write_text(json.dumps({
                "schema_version": 1, "deadline_monotonic": time.monotonic() + self.timeout,
            }), encoding="utf-8")
            result = subprocess.run(
                command, input=json.dumps(request, ensure_ascii=False).encode("utf-8"),
                capture_output=True, cwd=workdir, env=env, timeout=self.timeout, check=False,
            )
            return self._accept_result(result, request, workdir)
        except subprocess.TimeoutExpired as exc:
            raise archive_failure(self.evidence_root, workdir, request, self.sha256, "timeout",
                                  f"evaluator timed out after {self.timeout:g}s", stdout=exc.stdout,
                                  stderr=exc.stderr, timeout=self.timeout, secrets=secrets) from None
        except (ValueError, OSError) as exc:
            kind = "launch_error" if result is None else "process_exit" if result.returncode else "invalid_result"
            raise archive_failure(self.evidence_root, workdir, request, self.sha256, kind, exc,
                                  stdout=result.stdout if result else None, stderr=result.stderr if result else None,
                                  returncode=result.returncode if result else None,
                                  timeout=self.timeout, secrets=secrets) from None

    def _accept_result(self, result, request, workdir):
        if result.returncode:
            stderr = result.stderr.decode("utf-8", errors="replace")
            raise ValueError(f"evaluator exited {result.returncode}: {stderr[-500:]}")
        stdout = result.stdout.decode("utf-8")
        if len(stdout) > 65536:
            raise ValueError("evaluator response exceeds 64 KiB")
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError as exc:
            raise ValueError("evaluator must print one JSON result") from exc
        if not isinstance(payload, dict):
            raise ValueError("evaluator result must be an object")
        score = payload.get("score")
        if isinstance(score, bool) or not isinstance(score, (float, int)) or not math.isfinite(score) or not 0 <= score <= 1:
            raise ValueError("evaluator score must be a finite number from 0 to 1")
        paths = payload.get("artifact_paths")
        if not isinstance(paths, list) or not paths or len(paths) > 20:
            raise ValueError("evaluator must provide 1-20 artifact paths")
        evidence = []
        for name in paths:
            if not isinstance(name, str) or not name or Path(name).is_absolute():
                raise ValueError("evaluator artifact path must be relative")
            artifact = (workdir / name).resolve()
            if not artifact.is_relative_to(workdir) or not artifact.is_file():
                raise ValueError(f"evaluator artifact is missing or outside workdir: {name}")
            if artifact.stat().st_size > 10_000_000:
                raise ValueError("evaluator artifact exceeds 10 MB")
            content = artifact.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            destination = self.evidence_root / digest[:2] / digest
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not destination.exists():
                with NamedTemporaryFile("wb", dir=destination.parent, delete=False) as output:
                    output.write(content)
                    staged = Path(output.name)
                staged.replace(destination)
            evidence.append({"sha256": digest, "path": str(destination), "bytes": len(content)})
        response = {"score": float(score), "evidence": evidence}
        if "cost_usd" in payload:
            cost = payload["cost_usd"]
            if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not math.isfinite(cost) or cost < 0:
                raise ValueError("evaluator cost_usd must be a finite nonnegative number")
            response["cost_usd"] = float(cost)
        if "feedback" in payload:
            feedback = payload["feedback"]
            if not isinstance(feedback, str) or len(feedback) > 4000:
                raise ValueError("evaluator feedback must be text of at most 4000 characters")
            response["feedback"] = feedback
        return self.finish_result(response, payload, request, workdir)

    def prepare_request(self, workdir, candidate, case):
        return {"schema_version": 1, "case": case,
                "candidate": candidate.to_dict() if candidate is not None else None}

    def finish_result(self, response, payload, request, workdir):
        return response
