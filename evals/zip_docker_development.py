"""Exercise only a fresh ZIP development fixture with a scripted HTTP model and Docker."""

import argparse
import json
from pathlib import Path
import shlex
import os
import pwd
import subprocess
import sys
import uuid
from contextlib import chdir

from evals.mission_gateway_turn_gate.run import _model_server
from plugins.mission_control.learning_runner import ProcessEvaluator
from plugins.mission_control.study_docker_runner import IMAGE, _supervise
from plugins.mission_control.study_oracles import DOCKER_FAMILY, prepare


def _timeout_cleanup(root):
    owner = Path(pwd.getpwuid(os.getuid()).pw_dir)
    env = {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
           "HOME": str(root), "DOCKER_HOST": "unix://" + str(owner / ".colima/nara-eval/docker.sock"),
           "DOCKER_CONFIG": str(owner / ".nara-eval-docker")}
    task = "zip-study-" + uuid.uuid4().hex
    cid = subprocess.check_output(["docker", "run", "-d", "--pull=never", "--network=none",
                                   "--label", "nara-agent=1", "--label", "nara-task-id=" + task,
                                   IMAGE, "sleep", "60"], env=env, text=True, timeout=10).strip()
    work = root / "timeout"
    work.mkdir()
    try:
        with chdir(work):
            Path("owned-container.id").write_text(cid, encoding="ascii")
            try:
                _supervise([sys.executable, "-c", "import time;time.sleep(30)"], b"", env, task, timeout=.2)
            except subprocess.TimeoutExpired:
                pass
            else:
                raise AssertionError("timeout produced a normal completion")
        if subprocess.check_output(["docker", "ps", "-aq", "--filter", "id=" + cid], env=env, timeout=5).strip():
            raise AssertionError("timeout left its dedicated container")
    finally:
        subprocess.run(["docker", "rm", "-f", cid], env=env, capture_output=True, timeout=10, check=False)


def run(root):
    observed = []
    script = """import json, zipfile
with zipfile.ZipFile('source.zip') as archive:
    rows = archive.infolist()
regular = [r for r in rows if not r.is_dir()]
with open('manifest.json','w') as output:
    json.dump(dict(files=sorted(r.filename for r in regular), total_file_bytes=sum(r.file_size for r in regular), directory_count=len(rows)-len(regular)),output)
print('study-development-terminal-receipt')
"""

    def reply(body):
        names = {row["function"]["name"] for row in body.get("tools", [])}
        if names != {"terminal"}:
            raise ValueError("development model requires exactly the terminal schema")
        results = [row for row in body["messages"] if row.get("role") == "tool"]
        if results:
            observed.append("study-development-terminal-receipt" in str(results[-1]["content"]))
            return {"role": "assistant", "content": "Manifest written."}
        return {"role": "assistant", "content": "", "tool_calls": [
            {"id": "development-zip-call", "type": "function",
             "function": {"name": "terminal", "arguments": json.dumps({"command": "python -c " + shlex.quote(script)})}}]}

    case = {"case_id": "development-scripted", "members": [
        {"name": "lago/", "text": ""}, {"name": "lago/folha.txt", "text": "brisa"}]}
    with _model_server(reply) as (url, calls):
        prepare(root / "protocol", "fixture-study", url, family=DOCKER_FAMILY)
        evaluator = ProcessEvaluator(root / "protocol/transfer.py", root / "evidence", timeout=120)
        result = evaluator(None, case)
    if result["score"] != 1 or observed != [True]:
        raise RuntimeError("scripted terminal did not complete the ZIP task")
    _timeout_cleanup(root)
    return {"development_only": True, "timeout_container_removed": True, "model_requests": len(calls), **result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    print(json.dumps(run(parser.parse_args().output.resolve()), indent=2))
