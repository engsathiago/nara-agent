"""A preliminary transfer probe keeps incomplete model runs out of score deltas."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from evals.file_repair_transfer import run as probe


@pytest.mark.parametrize("outcome", ["timeout", "process_exit"])
def test_probe_incomplete_run_has_no_task_score_or_delta(tmp_path, monkeypatch, capsys, outcome):
    home = tmp_path / "profile"
    home.mkdir()
    (home / "config.yaml").write_text("model: {}\n", encoding="utf-8")
    expected = b"complete file"
    plan = {
        "case_id": "fresh-file", "order": ["baseline", "candidate"],
        "endpoint": "http://127.0.0.1:11434/v1", "model": "fixture",
        "expected_content": expected.decode(),
        "expected_sha256": hashlib.sha256(expected).hexdigest(),
        "output_file": "answer.txt", "prompt": "write a file",
        "candidate_steps": ["verify the bytes"], "toolsets": "file,terminal",
        "max_turns": 2, "run_budget_seconds": 10, "process_timeout_seconds": 10,
    }
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    output = tmp_path / "runs"
    monkeypatch.setattr(sys, "argv", ["run", "--output", str(output),
                                      "--nara-home", str(home), "--plan", str(plan_path)])

    def agent(command, **_kwargs):
        assert command[:3] == [sys.executable, "-m", "nara_cli.main"]
        workdir = Path(command[command.index("--in") + 1])
        if workdir.name == "candidate":
            if outcome == "timeout":
                raise subprocess.TimeoutExpired(command, 10, output=b"partial")
            return subprocess.CompletedProcess(command, 7, b"partial", b"transport error")
        (workdir / "answer.txt").write_bytes(expected)
        return subprocess.CompletedProcess(command, 0, b"complete", b"")

    monkeypatch.setattr(probe.subprocess, "run", agent)
    probe.main()
    report = json.loads(capsys.readouterr().out)
    assert report["runs"][0]["status"] == "scored"
    assert report["runs"][0]["score"] == 1
    assert report["runs"][1]["status"] == "unscored"
    assert report["runs"][1]["reason"] == outcome
    assert report["runs"][1]["score"] is None
    assert report["delta"] is None
