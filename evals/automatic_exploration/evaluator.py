"""Independent fixed numeric rubric for synthetic scoped exploration cases."""

import json
from pathlib import Path
import re
import sys


def evaluate(request):
    case = request["case"]
    match = re.search(r"CASE_ID: ([a-z]+)", case["task"]["context"])
    if match is None:
        raise ValueError("Synthetic case ID absent")
    identity = match.group(1)
    expected = str(sum(case["oracle"]["values"][identity]))
    observed = case["outcome"]["summary"]
    proof = {"case_id": identity, "expected": expected, "observed": observed,
             "worker_id": case["execution"]["identity"]["worker_id"],
             "execution_pair": case["execution"].get("execution_pair"),
             "oracle_received": bool(case["oracle"].get("private_marker")),
             "score": float(observed == expected)}
    Path("proof.json").write_text(json.dumps(proof), encoding="utf-8")
    return {"score": proof["score"], "artifact_paths": ["proof.json"],
            "feedback": "Exact numeric check on a declared synthetic development case."}


if __name__ == "__main__":
    print(json.dumps(evaluate(json.load(sys.stdin))))
