"""A failed subprocess retains diagnostics, never an invented task score."""

import hashlib
import json
from pathlib import Path
import traceback

import pytest

from plugins.mission_control.learning_failure import EvaluationFailure
from plugins.mission_control.learning_runner import ProcessEvaluator


def receipt(error):
    path = Path(error.evidence["path"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == error.evidence["sha256"]
    value = json.loads(path.read_text())
    assert value["status"] == "unscored" and value["score"] is None
    for row in value["diagnostics"]:
        assert hashlib.sha256(Path(row["path"]).read_bytes()).hexdigest() == row["sha256"]
        assert row["bytes"] <= 65536
    return value


def test_process_exit_preserves_declared_logs_and_redacts_forwarded_secret(tmp_path, monkeypatch):
    evaluator = tmp_path / "broken.py"
    evaluator.write_text(
        "import os,sys,json\nfrom pathlib import Path\n"
        "secret=os.environ['OLLAMA_API_KEY']\n"
        "Path('worker.stderr').write_text('terminal failed: '+secret+'\\n'+'x'*70000)\n"
        "Path('evaluation-diagnostics.json').write_text(json.dumps({'artifact_paths':['worker.stderr']}))\n"
        "print('transient fixture output',flush=True)\n"
        "print('transport error: '+secret,file=sys.stderr,flush=True)\n"
        "raise SystemExit(7)\n")
    run = ProcessEvaluator(evaluator, tmp_path / "evidence")
    monkeypatch.setenv("OLLAMA_API_KEY", "synthetic-forwarded-secret")
    monkeypatch.setenv("NARA_EVAL_CLOUD_ORACLE_SHA256", run.sha256)
    with pytest.raises(EvaluationFailure, match="evaluator exited 7") as caught:
        run(None, {"case_id": "development"})
    value = receipt(caught.value)
    assert value["failure_kind"] == "process_exit" and value["returncode"] == 7
    assert value["evaluator_sha256"] == run.sha256
    logs = {row["name"]: row for row in value["diagnostics"]}
    assert logs["worker.stderr"]["truncated"]
    assert "[REDACTED]" in Path(logs["worker.stderr"]["path"]).read_text()
    assert "synthetic-forwarded-secret" not in str(caught.value)
    assert "synthetic-forwarded-secret" not in "".join(traceback.format_exception(caught.value))
    assert all(b"synthetic-forwarded-secret" not in Path(row["path"]).read_bytes()
               for row in value["diagnostics"])


@pytest.mark.platforms("posix")
@pytest.mark.parametrize("stop", ["exit", "timeout"])
def test_docker_supervisor_retains_worker_agent_log_with_empty_process_streams(tmp_path, monkeypatch, stop):
    from plugins.mission_control import study_docker_runner

    class WorkerEvaluator(ProcessEvaluator):
        def prepare_request(self, workdir, candidate, case):
            (workdir / "profile/MEMORY.md").write_text("UNRELATED-PRIVATE-CONTEXT")
            return super().prepare_request(workdir, candidate, case)

    evaluator = tmp_path / "worker_failure.py"
    worker = (
        "import os,threading\nfrom pathlib import Path\n"
        "logs=Path('profile/logs');logs.mkdir(parents=True,exist_ok=True)\n"
        "(logs/'agent.log').write_text('terminal syntax error: unexpected EOF '+"
        "os.environ['OLLAMA_API_KEY']+'\\n'+'x'*70000)\n"
        + ("raise SystemExit(7)\n" if stop == "exit" else "threading.Event().wait(60)\n")
    )
    evaluator.write_text(
        "import os,sys\nfrom unittest.mock import patch\n"
        f"sys.path.insert(0,{str(Path(study_docker_runner.__file__).resolve().parents[2])!r})\n"
        "from plugins.mission_control.study_docker_runner import _supervise\n"
        # No Docker workload: only the daemon's empty-container response is substituted.
        "with patch('subprocess.check_output',return_value=b''):\n"
        f" result=_supervise([sys.executable,'-c',{worker!r}],b'',dict(os.environ),'fixture',timeout=2)\n"
        "raise SystemExit(result)\n")
    run = WorkerEvaluator(evaluator, tmp_path / "evidence", timeout=30)
    monkeypatch.setenv("OLLAMA_API_KEY", "synthetic-worker-credential")
    monkeypatch.setenv("NARA_EVAL_CLOUD_ORACLE_SHA256", run.sha256)
    with pytest.raises(EvaluationFailure) as caught:
        run(None, {"case_id": "development-diagnostics"})
    value = receipt(caught.value)
    logs = {row["name"]: row for row in value["diagnostics"]}
    agent_log = logs["profile/logs/agent.log"]
    contents = Path(agent_log["path"]).read_text()
    assert contents.startswith("terminal syntax error: unexpected EOF [REDACTED]\n")
    assert agent_log["truncated"]
    assert logs["worker.stdout"]["bytes"] == logs["worker.stderr"]["bytes"] == 0
    assert all(b"synthetic-worker-credential" not in Path(row["path"]).read_bytes()
               and b"UNRELATED-PRIVATE-CONTEXT" not in Path(row["path"]).read_bytes()
               for row in value["diagnostics"])


def test_timeout_retains_partial_output_without_promoting_an_outside_diagnostic(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("OUTSIDE-CONTENT")
    evaluator = tmp_path / "timeout.py"
    evaluator.write_text(
        "import sys,json,threading\nfrom pathlib import Path\n"
        f"Path('alias').symlink_to({str(outside)!r})\n"
        "Path('evaluation-diagnostics.json').write_text(json.dumps({'artifact_paths':['alias']}))\n"
        "print('started and waiting',flush=True)\n"
        "threading.Event().wait(30)\n")
    with pytest.raises(EvaluationFailure, match="evaluator timed out") as caught:
        ProcessEvaluator(evaluator, tmp_path / "evidence", timeout=2)(None, {"case_id": "timeout"})
    value = receipt(caught.value)
    assert value["failure_kind"] == "timeout" and value["returncode"] is None
    assert "symlinks" in value["diagnostics_rejected"]
    assert len(value["diagnostics"]) == 1
    assert Path(value["diagnostics"][0]["path"]).read_text() == "started and waiting\n"


@pytest.mark.parametrize("output", [b"not JSON", b"\xff"])
def test_invalid_response_retains_confirmed_exit_and_unscored_diagnostic(tmp_path, output):
    evaluator = tmp_path / "invalid.py"
    evaluator.write_text(f"import sys\nsys.stdout.buffer.write({output!r})\n")
    with pytest.raises(EvaluationFailure) as caught:
        ProcessEvaluator(evaluator, tmp_path / "evidence")(None, {"case_id": "invalid"})
    value = receipt(caught.value)
    assert value["failure_kind"] == "invalid_result" and value["returncode"] == 0
    assert Path(value["diagnostics"][0]["path"]).read_text() == output.decode("utf-8", errors="replace")


@pytest.mark.platforms("macos")
def test_docker_export_refuses_insufficient_outer_deadline_before_starting_worker(tmp_path):
    from plugins.mission_control.study_oracles import DOCKER_FAMILY, prepare

    prepare(tmp_path / "protocol", "fixture", "http://127.0.0.1:1/v1", family=DOCKER_FAMILY)
    evaluator = ProcessEvaluator(tmp_path / "protocol/transfer.py", tmp_path / "evidence", timeout=2)
    with pytest.raises(EvaluationFailure, match="insufficient evaluator time") as caught:
        evaluator(None, {"case_id": "deadline", "members": []})
    value = receipt(caught.value)
    assert value["failure_kind"] == "process_exit"
    assert value["timeout_seconds"] == 2 and value["returncode"] != 0


def test_holdout_failure_is_visible_in_study_without_feedback_or_activation(tmp_path, monkeypatch, capsys):
    from nara_constants import reset_nara_home_override
    from plugins.mission_control import register
    from tests.plugins.mission_control.test_study_cycle import _adaptive_model, _cycle_setup
    from tests.plugins.mission_control.test_plugin import _Context

    home, token, parser, registry, plan, evaluator, argv = _cycle_setup(tmp_path, monkeypatch, capsys)
    evaluator.write_text(
        "import json,sys\nfrom pathlib import Path\n"
        "request=json.load(sys.stdin)\n"
        "if request['case']['case_id']=='holdout':\n"
        " print('reserved diagnostic',file=sys.stderr)\n"
        " raise SystemExit(9)\n"
        "Path('proof').write_text('development completed')\n"
        "print(json.dumps({'score':1,'artifact_paths':['proof']}))\n")
    calls = []
    try:
        ctx = _Context()
        ctx.llm = _adaptive_model(calls)
        register(ctx)
        ctx.command["handler_fn"](parser.parse_args(argv))
        result = json.loads(capsys.readouterr().out)
        assert result["status"] == "failed" and result["holdout_started"]
        assert result["transfer"] is None and result["cost_unknown"]
        proof = result["failure_evidence"]
        assert json.loads(Path(proof["path"]).read_text())["returncode"] == 9
        assert registry.gap(plan.gap_id)["state"] == "unresolved" and registry.current() == []
        assert len(calls) == 1 and "reserved diagnostic" not in json.dumps(calls)
        assert not list((home / "skills").glob("nara-learned-*"))
    finally:
        reset_nara_home_override(token)
