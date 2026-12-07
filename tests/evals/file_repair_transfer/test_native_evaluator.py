"""A missing agent result is not evidence that a native skill performed worse."""

import hashlib
import io
import json
import subprocess
import sys
import time

import pytest

from evals.file_repair_transfer import native_evaluator


@pytest.mark.parametrize("outcome", ["timeout", "missing_result"])
def test_incomplete_native_run_is_unscored_with_diagnostics(tmp_path, monkeypatch, outcome):
    monkeypatch.chdir(tmp_path)
    home = tmp_path / "profile"
    home.mkdir()
    monkeypatch.setenv("NARA_HOME", str(home))
    expected = b"exact bytes"
    case = {
        "case_id": "reserved", "endpoint": "http://127.0.0.1:11434/v1",
        "model": "fixture", "expected_content": expected.decode(),
        "expected_sha256": hashlib.sha256(expected).hexdigest(),
        "prompt": "write exact bytes", "output_file": "answer.txt",
        "run_budget_seconds": 10, "max_turns": 2,
        "process_timeout_seconds": 10,
    }
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"case": case, "candidate": None})))
    (tmp_path / "evaluation-context.json").write_text(
        json.dumps({"deadline_monotonic": time.monotonic() + 30}), encoding="utf-8")

    def incomplete(*_args, **_kwargs):
        if outcome == "timeout":
            raise subprocess.TimeoutExpired(["nara"], 10, output=b"partial turn")
        return subprocess.CompletedProcess(["nara"], 0, b'{"type":"tool_use"}\n', b"")

    monkeypatch.setattr(native_evaluator.subprocess, "run", incomplete)
    with pytest.raises(ValueError, match="unscored"):
        native_evaluator.main()
    report = json.loads((tmp_path / "result.json").read_text())
    assert report["score"] is None
    assert report["status"] == "unscored"
    assert report["reason"] == outcome
    declared = json.loads((tmp_path / "evaluation-diagnostics.json").read_text())
    assert {"stdout.txt", "stderr.txt", "result.json"} == set(declared["artifact_paths"])
