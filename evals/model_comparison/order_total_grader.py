"""Standalone exact oracle for a small order-filtering and arithmetic task."""

import json
from pathlib import Path
import sys


def main():
    case = json.load(sys.stdin)["case"]
    approved = [row for row in case["oracle"]["lines"] if row["status"] == "approved"]
    expected = {
        "approved_ids": [row["id"] for row in approved],
        "total_cents": sum(row["quantity"] * row["unit_cents"] for row in approved),
    }
    observed = case["response"]
    valid = (isinstance(observed, dict)
             and isinstance(observed.get("approved_ids"), list)
             and all(isinstance(value, str) for value in observed["approved_ids"])
             and type(observed.get("total_cents")) is int)
    score = float(valid and observed == expected)
    Path("grade.json").write_text(json.dumps({
        "case_id": case["case_id"], "expected": expected,
        "actual": observed, "score": score,
    }, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"score": score, "artifact_paths": ["grade.json"]}))


if __name__ == "__main__":
    main()
