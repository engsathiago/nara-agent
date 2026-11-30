"""Fixed synthetic research/code rubric; no model judges the generated answer."""

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def evaluate(request):
    case = request["case"]
    match = re.search(r"CASE_JSON: (.+) END_CASE_JSON", case["task"]["context"])
    if match is None:
        raise ValueError("Synthetic case payload missing")
    task = json.loads(match.group(1))
    proof = {"case_id": task["case_id"], "kind": task["kind"],
             "private_oracle_received": bool(case["oracle"].get("private_marker"))}
    artifacts = ["proof.json"]
    if task["kind"] == "research":
        proof.update(expected=case["oracle"]["research_expected"], observed=case["outcome"]["summary"])
        proof["score"] = float(proof["expected"] == proof["observed"])
    else:
        source = Path(task["output_path"]).read_bytes()
        Path("delivered.py").write_bytes(source)
        artifacts.append("delivered.py")
        result = subprocess.run([sys.executable, "delivered.py"], input=json.dumps(task["values"]),
                                text=True, capture_output=True, timeout=3, check=False)
        proof.update(expected=str(sum(task["values"])), observed=result.stdout.strip(),
                     exit_code=result.returncode, stderr=result.stderr[:2000],
                     delivered_sha256=hashlib.sha256(source).hexdigest())
        proof["score"] = float(result.returncode == 0 and proof["expected"] == proof["observed"])
    Path("proof.json").write_text(json.dumps(proof), encoding="utf-8")
    return {"score": proof["score"], "artifact_paths": artifacts,
            "feedback": "Fixed synthetic source/code check; not a general competence benchmark."}


if __name__ == "__main__":
    print(json.dumps(evaluate(json.load(sys.stdin))))
