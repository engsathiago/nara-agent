"""Synthetic independent exact-sum rubric for the ordinary-worker wiring proof."""

import json
from pathlib import Path
import re
import sys


def evaluate(request):
    case = request["case"]
    match = re.search(r"CASE_JSON: (.+) END_CASE_JSON", case["task"]["context"])
    if match is None:
        raise ValueError("Synthetic case payload absent")
    payload = json.loads(match.group(1))
    expected = str(sum(payload["values"]))
    observed = case["outcome"]["summary"]
    proof = {"case_id": payload["case_id"], "expected": expected, "observed": observed,
             "score": float(observed == expected), "rubric": "exact-sum-v1",
             "independent_process": True, "oracle_received": bool(case.get("oracle", {}).get("private_marker"))}
    Path("proof.json").write_text(json.dumps(proof), encoding="utf-8")
    return {"score": proof["score"], "artifact_paths": ["proof.json"],
            "feedback": "Exact integer comparison against the independently computed sum."}


if __name__ == "__main__":
    print(json.dumps(evaluate(json.load(sys.stdin))))
